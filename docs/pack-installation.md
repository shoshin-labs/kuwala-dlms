# Bundles on the box

**Manage Library > Bundles** installs, updates and removes bundles from the
Kuwala library. It uses the existing staff session, private-curator permissions
and CSRF boundary, and proxies only fixed commands to
`/run/oasis-pack-installer/control.sock`. There are no user-controlled paths,
origins, shell commands or credentials. The socket must have the reviewed
kuwala:oasis-library identity and a root-owned parent; kernel peer identity is
checked before an operation is sent.

The installer itself lives in kuwala-station (`box_pack_installer/`) and is
updated on its own: see `deploy/pack-installer/README.md` there. Until it is
commissioned, the panel says it is unavailable and the rest of the library
works normally.

## What staff see

A bundle can hold PDFs, Kiwix libraries, or both. The panel joins the two by
bundle id and shows one state: Not installed, Partly installed, Update
available, Installed, or No longer offered.

- Installing a bundle keeps the ones already there. Bundles already installed
  move to their newest release at the same time.
- A bundle with both kinds installs its PDFs first and then its Kiwix
  libraries. If the PDFs fail, the Kiwix step does not start. The page starts
  the second step, so if it is closed in between, the bundle stays "Partly
  installed" and can be installed again to finish.
- Removing asks for confirmation. A bundle that is no longer offered keeps
  working, but it has to be removed before other PDFs can be installed.
- A refused or failed job shows its reason in plain words. The installer sends
  a short code (`pack:<code>`); its details stay in the box's private
  `diagnostic.json`.
- Undo goes back one successful PDF change. The browser cannot choose another
  generation.

Polling runs only while a job is active. After a POST with an unknown outcome
the panel reads the status before offering another action.

## Older installers

An installer without the Kiwix commands or the installed list still works. The
panel then shows PDFs only, without installed states or removal.

## Release

Deploy this curator release only after preview and device runtime CI pass on the
exact head and the merged commit, using the existing paired backup and
preserved staff key.

The tests use synthetic sources and service responses. They do not prove
physical phone behaviour, real power-loss recovery or the Kiwix lane on a box;
those need live signed-in acceptance.
