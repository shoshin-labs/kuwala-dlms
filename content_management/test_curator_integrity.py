"""Regressions for authoring data loss, spreadsheet flags and legacy exports."""
import io
import json
from pathlib import Path
import tempfile
import zipfile
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from content_management.management.commands.seed_oasis_preview import sample_pdf
from content_management.models import Content, LibraryFolder, LibraryVersion, Metadata, MetadataType


class CuratorIntegrityTests(TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.originals = self.root / 'media' / 'contents'
        self.originals.mkdir(parents=True)
        override = override_settings(MEDIA_ROOT=str(self.root / 'media'),
            CONTENTS_ROOT=str(self.originals), BUILDS_ROOT=str(self.root / 'builds'),
            OASIS_CURATOR_ENABLED=True, ROOT_URLCONF='dlms.urls')
        override.enable()
        self.addCleanup(override.disable)
        self.client = APIClient()
        self.version = LibraryVersion.objects.create(library_name='Review fixtures', version_number='safe-v1')
        self.folder = LibraryFolder.objects.create(version=self.version, folder_name='Farming')
        self.kind = MetadataType.objects.create(name='Keywords')
        self.tag = Metadata.objects.create(type=self.kind, name='original metadata')
        self.source = sample_pdf('Curator integrity synthetic fixture')
        self.document = Content(title='Existing original', display_title='Original title',
            description='Original description', active=True, duplicatable=True, copyright_notes='Original credit')
        self.document.content_file.save('original.pdf', ContentFile(self.source))
        self.document.metadata.add(self.tag)
        self.folder.library_content.add(self.document)

    def spreadsheet(self, rows, **extra):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post('/api/content_bulk_add/',
                {'sheet_data': json.dumps(rows), **extra}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['data']

    def assert_original_preserved(self):
        self.document.refresh_from_db()
        self.assertEqual(self.document.description, 'Original description')
        self.assertEqual(self.document.display_title, 'Original title')
        self.assertEqual(set(self.document.metadata.values_list('pk', flat=True)), {self.tag.pk})
        self.assertEqual(set(self.document.libraryfolder_set.values_list('pk', flat=True)), {self.folder.pk})
        self.assertEqual(Path(self.document.content_file.path).read_bytes(), self.source)

    def test_invalid_metadata_cell_preserves_existing_record_original_and_memberships(self):
        result = self.spreadsheet([{'Title': self.document.title, 'Keywords': 123,
            'Display Title': 'Must not replace', 'Description': 'Must not save'}])
        self.assertEqual(result['success_count'], 0)
        self.assertEqual(len(result['unsuccessful_uploads']), 1)
        self.assert_original_preserved()

    def test_failure_after_metadata_clear_rolls_back_the_complete_existing_row(self):
        with patch('content_management.utils.Metadata.objects.get_or_create', side_effect=RuntimeError('Fixture database failure')):
            result = self.spreadsheet([{'Title': self.document.title, 'Keywords': 'replacement',
                'Description': 'Must roll back'}])
        self.assertEqual(result['success_count'], 0)
        self.assert_original_preserved()

    def test_failed_row_does_not_prevent_a_later_valid_row(self):
        result = self.spreadsheet([{'Title': self.document.title, 'Keywords': 123},
            {'Title': self.document.title, 'Keywords': 'valid replacement', 'Description': 'Saved second row'}])
        self.assertEqual(result['success_count'], 1)
        self.assertEqual(len(result['unsuccessful_uploads']), 1)
        self.document.refresh_from_db()
        self.assertEqual(self.document.description, 'Saved second row')
        self.assertEqual(list(self.document.metadata.values_list('name', flat=True)), ['valid replacement'])
        self.assertEqual(Path(self.document.content_file.path).read_bytes(), self.source)

    def test_spreadsheet_false_updates_both_flags(self):
        result = self.spreadsheet([{'Title': self.document.title, 'Active': False, 'Duplicatable': False}])
        self.assertEqual(result['success_count'], 1)
        self.document.refresh_from_db()
        self.assertFalse(self.document.active)
        self.assertFalse(self.document.duplicatable)

    def test_blank_flags_leave_existing_values_unchanged(self):
        self.spreadsheet([{'Title': self.document.title, 'Active': '', 'Duplicatable': ''}])
        self.document.refresh_from_db()
        self.assertTrue(self.document.active)
        self.assertTrue(self.document.duplicatable)

    def test_false_flags_on_new_import_override_model_defaults(self):
        source = self.root / 'import'
        source.mkdir()
        (source / 'new.pdf').write_bytes(sample_pdf('Different synthetic import fixture'))
        result = self.spreadsheet([{'Title': 'Inactive import', 'File Name': 'new.pdf',
            'Active': False, 'Duplicatable': False}], content_path=str(source),
            catalogue_version=self.version.pk, folder_ids=[self.folder.pk])
        self.assertEqual(result['success_count'], 1)
        item = Content.objects.get(title='Inactive import')
        self.assertFalse(item.active)
        self.assertFalse(item.duplicatable)
        self.assertEqual(set(item.libraryfolder_set.values_list('pk', flat=True)), {self.folder.pk})

    def test_batch_import_rows_cannot_read_files_outside_the_typed_folder(self):
        source = self.root / 'import'
        source.mkdir()
        secret = self.root / 'secret.pdf'
        secret.write_bytes(sample_pdf('Outside synthetic secret fixture'))
        (source / 'linked.pdf').symlink_to(secret)
        (source / 'folder.pdf').mkdir()
        rows = [{'Title': 'Escape %d' % index, 'File Name': name} for index, name in enumerate(
            ('../secret.pdf', str(secret), 'linked.pdf', 'folder.pdf', '', 'a\\b.pdf', None, 'missing.pdf'))]
        result = self.spreadsheet(rows, content_path=str(source),
            catalogue_version=self.version.pk, folder_ids=[self.folder.pk])
        self.assertEqual(result['success_count'], 0)
        self.assertEqual(len(result['unsuccessful_uploads']), len(rows))
        self.assertFalse(Content.objects.filter(title__startswith='Escape').exists())

    def test_batch_import_folder_must_be_inside_the_configured_root(self):
        allowed = self.root / 'imports'
        (allowed / 'batch').mkdir(parents=True)
        (allowed / 'batch' / 'ok.pdf').write_bytes(sample_pdf('Allowed synthetic import fixture'))
        outside = self.root / 'elsewhere'
        outside.mkdir()
        (outside / 'ok.pdf').write_bytes(sample_pdf('Outside synthetic import fixture'))
        (allowed / 'escape').symlink_to(outside, target_is_directory=True)
        row = {'Title': 'Rooted import', 'File Name': 'ok.pdf'}
        placement = {'catalogue_version': self.version.pk, 'folder_ids': [self.folder.pk]}
        with override_settings(OASIS_BULK_IMPORT_ROOT=str(allowed)):
            for folder in (outside, allowed / 'escape', self.originals, allowed / 'batch' / '..' / '..' / 'elsewhere', 'relative/batch'):
                with self.subTest(folder=str(folder)):
                    response = self.client.post('/api/content_bulk_add/', {
                        'sheet_data': json.dumps([row]), 'content_path': str(folder), **placement}, format='json')
                    self.assertEqual(response.status_code, 400, response.content)
                    self.assertFalse(Content.objects.filter(title='Rooted import').exists())
            result = self.spreadsheet([row], content_path=str(allowed / 'batch'), **placement)
        self.assertEqual(result['success_count'], 1, result)
        self.assertTrue(Content.objects.filter(title='Rooted import').exists())

    def test_metadata_values_search_by_field_name_part_exact_name_and_ids(self):
        other = MetadataType.objects.create(name='Language')
        maize = Metadata.objects.create(type=self.kind, name='Maize storage')
        Metadata.objects.create(type=self.kind, name='Irrigation')
        Metadata.objects.create(type=other, name='Maize (Chichewa)')
        values = Metadata.objects.filter(type=self.kind).count()

        def names(**params):
            response = self.client.get('/api/metadata/', {'page': 1, 'size': 20, **params})
            self.assertEqual(response.status_code, 200, response.content)
            return [item['name'] for item in response.json()['data']['results']]
        self.assertEqual(names(type=self.kind.pk, q='maize'), ['Maize storage'])
        self.assertEqual(len(names(type=self.kind.pk)), values)
        self.assertEqual(names(type=self.kind.pk, name='MAIZE STORAGE'), ['Maize storage'])
        self.assertEqual(names(type=self.kind.pk, name='Maize'), [])
        self.assertEqual(sorted(names(ids='%s,%s' % (maize.pk, self.tag.pk))), ['Maize storage', 'original metadata'])
        self.assertEqual(len(names()), Metadata.objects.count())
        page = self.client.get('/api/metadata/', {'type': self.kind.pk, 'page': 1, 'size': 1}).json()['data']
        self.assertEqual((len(page['results']), page['count']), (1, values))
        for params in ({'ids': 'x'}, {'type': 'Keywords'}, {'ids': ','.join(['1'] * 501)}):
            with self.subTest(params=params):
                self.assertEqual(self.client.get('/api/metadata/', params).status_code, 400)

    def test_export_rejects_absolute_traversal_and_unsafe_version_paths_before_writes(self):
        escape = self.root / 'outside'
        for number in (str(escape), '../outside', '.', '..', 'bad/child', 'bad\\child', 'a' * 161):
            with self.subTest(number=number):
                self.version.version_number = number
                self.version.save()
                response = self.client.post('/api/create_build/%s/' % self.version.pk)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertFalse(escape.exists())
                self.assertFalse((self.root / 'builds').exists())

    def test_export_rejects_a_symlink_destination_and_root(self):
        target = self.root / 'outside'
        target.mkdir()
        builds = self.root / 'builds'
        builds.mkdir()
        (builds / self.version.version_number).symlink_to(target, target_is_directory=True)
        self.assertEqual(self.client.post('/api/create_build/%s/' % self.version.pk).status_code, 400)
        (builds / self.version.version_number).unlink()
        builds.rmdir()
        builds.symlink_to(target, target_is_directory=True)
        self.assertEqual(self.client.post('/api/create_build/%s/' % self.version.pk).status_code, 400)
        self.assertEqual(list(target.iterdir()), [])

    def test_a_request_cannot_choose_which_file_an_export_copies(self):
        self.document.refresh_from_db()
        secret = self.root / 'secret.key'
        secret.write_text('synthetic secret')
        before = (self.document.file_name, self.document.filesize)
        response = self.client.patch('/api/contents/%s/' % self.document.pk,
                                     {'file_name': str(secret), 'filesize': 1, 'title': 'Renamed'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.document.refresh_from_db()
        self.assertEqual((self.document.file_name, self.document.filesize), before)
        self.assertEqual(self.document.title, 'Renamed')
        for name in (str(secret), '../../secret.key'):
            with self.subTest(name=name):
                Content.objects.filter(pk=self.document.pk).update(file_name=name)
                self.assertEqual(self.client.post('/api/create_build/%s/' % self.version.pk).status_code, 400)
                self.assertFalse((self.root / 'builds').exists())

    def test_copying_and_exporting_a_version_need_a_csrf_checked_request(self):
        browser = APIClient(enforce_csrf_checks=True)
        for path in ('/api/create_build/%s/', '/api/library_versions/%s/clone/'):
            with self.subTest(path=path):
                self.assertEqual(browser.get(path % self.version.pk).status_code, 405)
                self.assertEqual(browser.post(path % self.version.pk).status_code, 403)
        self.assertEqual(LibraryVersion.objects.count(), 1)
        self.assertFalse((self.root / 'builds').exists())
        self.assertEqual(self.client.post('/api/library_versions/%s/clone/' % self.version.pk).status_code, 200)
        self.assertEqual(LibraryVersion.objects.count(), 2)

    def test_spreadsheets_hold_typed_text_and_never_formulas(self):
        self.document.title = '=1+1'
        self.document.save()
        Metadata.objects.create(type=self.kind, name='=1+1')
        workbook = self.client.get('/api/contents/get_spreadsheet/')
        self.assertEqual(workbook.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(b''.join(workbook) )) as archive:
            self.assertNotIn(b'<f>', archive.read('xl/worksheets/sheet1.xml'))
            self.assertIn(b'=1+1', archive.read('xl/sharedStrings.xml'))
        rows = self.client.get('/api/spreadsheet/metadata/Keywords').content.decode().splitlines()
        self.assertIn("'=1+1", rows)
        self.assertIn('original metadata', rows)

    def test_copyright_notes_filter_returns_matching_documents_and_an_empty_result(self):
        match = self.client.get('/api/contents/', {'copyright_notes': 'Original credit'})
        self.assertEqual(match.status_code, 200, match.content)
        self.assertEqual([item['id'] for item in match.json()['data']['results']], [self.document.pk])
        missing = self.client.get('/api/contents/', {'copyright_notes': 'unrelated'})
        self.assertEqual(missing.status_code, 200, missing.content)
        self.assertEqual(missing.json()['data']['results'], [])
