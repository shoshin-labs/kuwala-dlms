import React, {Component} from "react"
import { ContentsAPI, active_search_option, MetadataAPI, SerializedMetadata, SerializedContent, LibraryVersionsAPI } from '../types'
import strings from '../locales/curator.en.json'
import ActionPanel from './action_panel'
import prettyByte from "pretty-bytes"

import {
    Grid as DataGrid,
    PagingPanel,
    Table,
    TableHeaderRow,
    TableSelection
} from "@devexpress/dx-react-grid-material-ui"
import {
    CustomPaging,
    PagingState,
    SortingState,
    Column,
    SelectionState, IntegratedSelection 
} from "@devexpress/dx-react-grid"
import { ExpansionPanel, ExpansionPanelSummary, Typography, Grid, ExpansionPanelDetails, TextField, Container, Select, MenuItem, InputLabel, FormControl, } from '@material-ui/core'
import { update_state } from '../utils'
import { KeyboardDatePicker } from '@material-ui/pickers'
import { Autocomplete } from '@material-ui/lab'
import moment from "moment"


interface ContentSearchProps {
    on_view?: (row: SerializedContent) => void
    on_edit?: (row: SerializedContent) => void
    on_delete?: (row: SerializedContent) => void
    on_toggle_active?: (row: SerializedContent) => void
    on_add?: (row: SerializedContent) => void
    contents_api: ContentsAPI
    metadata_api: MetadataAPI
    versions_api?: LibraryVersionsAPI
    selection?: boolean
}

interface ContentSearchState {
    is_open: boolean
    is_show_column_open: boolean
}

export default class ContentSearch extends Component<ContentSearchProps, ContentSearchState> {
    columns: Column[]
    page_sizes: number[]

    update_state: (update_func: (draft: ContentSearchState) => void) => Promise<void>

    constructor(props: ContentSearchProps) {
        super(props)
        
        this.page_sizes = [10, 25, 100]
        
        this.state = {
            is_open: false,
            is_show_column_open: false
        }

        const {
            on_edit,
            on_delete,
            on_toggle_active,
            on_view,
            on_add
        } = props

        this.columns = [
            {name: "actions", title: strings.search_column_actions, getCellValue: (display_row: any) => (
                <ActionPanel
                    row={display_row}
                    editFn={on_edit === undefined ? undefined : () => on_edit(display_row)}
                    viewFn={on_view === undefined ? undefined : () => on_view(display_row)}
                    addFn={on_add === undefined ? undefined : () => on_add(display_row)}
                />
            )},
            {name: "title", title: strings.search_column_title},
            {name: "description", title: strings.search_column_description},
            {name: "published_year", title: strings.search_column_published_year},
            {name: "file_name", title: strings.search_column_file_name}
        ]

        this.update_state = update_state.bind(this)

    }

    render() {
        const {
            contents_api,
            metadata_api,
        } = this.props
        return (
            <>
                <ExpansionPanel expanded={this.state.is_open} onChange={(_:any, expanded: boolean) => {
                    this.update_state(draft => {
                        draft.is_open = expanded
                    })
                }}>
                    <ExpansionPanelSummary>
                        <Typography variant={"h6"}>Search</Typography>
                    </ExpansionPanelSummary>
                    <ExpansionPanelDetails>
                        <Grid container spacing={2}>
                            <Grid item xs={12} sm={6} md={4}>
                                <TextField
                                    fullWidth
                                    label={strings.search_title}
                                    value={contents_api.state.search.title}
                                    onChange={(evt) => {
                                        evt.persist()
                                        contents_api.update_search_state(draft => {
                                            draft.title = evt.target.value
                                        })
                                    }}
                                />
                            </Grid>
                            <Grid item xs={12} sm={6} md={4}>
                                <TextField
                                    fullWidth
                                    label={strings.search_display_title}
                                    value={contents_api.state.search.display_title}
                                    onChange={(evt) => {
                                        evt.persist()
                                        contents_api.update_search_state(draft => {
                                            draft.display_title = evt.target.value
                                        })
                                    }}
                                />
                            </Grid>
                            <Grid item xs={12} sm={6} md={4}>
                                <TextField
                                    fullWidth
                                    label={strings.search_filename}
                                    value={contents_api.state.search.file_name}
                                    onChange={(evt) => {
                                        evt.persist()
                                        contents_api.update_search_state(draft => {
                                            draft.file_name = evt.target.value
                                        })
                                    }}
                                />
                            </Grid>
                            <Grid item xs={12} sm={6} md={4}>
                                <TextField
                                    fullWidth
                                    label={strings.search_copyright_notes}
                                    value={contents_api.state.search.copyright_notes}
                                    onChange={(evt) => {
                                        evt.persist()
                                        contents_api.update_search_state(draft => {
                                            draft.copyright_notes = evt.target.value
                                        })
                                    }}
                                />
                            </Grid>
                            <Grid item xs={12} sm={6} md={3}>
                                <TextField
                                    fullWidth
                                    label={strings.search_years_from}
                                    value={contents_api.state.search.years_from === null ?
                                        "" : contents_api.state.search.years_from}
                                    InputProps={{inputProps: {min: 0, max: 2100}}}
                                    type={"number"}
                                    onChange={(evt) => {
                                        evt.persist()
                                        const parsed = parseInt(evt.target.value)
                                        contents_api.update_search_state(draft => {
                                            draft.years_from = isNaN(parsed) ? null : parsed
                                        })
                                    }}
                                />
                            </Grid>
                            <Grid item xs={12} sm={6} md={3}>
                                <TextField
                                    fullWidth
                                    label={strings.search_years_to}
                                    value={contents_api.state.search.years_to === null ?
                                        "" : contents_api.state.search.years_to}
                                    InputProps={{inputProps: {min: 0, max: 2100}}}
                                    type={"number"}
                                    onChange={(evt) => {
                                        evt.persist()
                                        const parsed = parseInt(evt.target.value)
                                        contents_api.update_search_state(draft => {
                                            draft.years_to = isNaN(parsed) ? null : parsed
                                        })
                                    }}
                                />
                            </Grid>
                            <Grid item xs={12} sm={6} md={3}>
                                <TextField
                                    fullWidth
                                    label={strings.search_filesize_from}
                                    value={contents_api.state.search.file_size_from === null ?
                                        "" : contents_api.state.search.file_size_from}
                                    InputProps={{inputProps: {min: 0, max: 1000000000000}}}
                                    type={"number"}
                                    onChange={(evt) => {
                                        evt.persist()
                                        const parsed = parseInt(evt.target.value)
                                        contents_api.update_search_state(draft => {
                                            draft.file_size_from = isNaN(parsed) ? null : parsed
                                        })
                                    }}
                                />
                            </Grid>
                            <Grid item xs={12} sm={6} md={3}>
                                <TextField
                                    fullWidth
                                    label={strings.search_filesize_to}
                                    value={contents_api.state.search.file_size_to === null ?
                                        "" : contents_api.state.search.file_size_to}
                                    InputProps={{inputProps: {min: 0, max: 1000000000000}}}
                                    type={"number"}
                                    onChange={(evt) => {
                                        evt.persist()
                                        const parsed = parseInt(evt.target.value)
                                        contents_api.update_search_state(draft => {
                                            draft.file_size_to = isNaN(parsed) ? null : parsed
                                        })
                                    }}
                                />
                            </Grid>
                            <Grid item xs={12} sm={6} md={3}>
                                <KeyboardDatePicker
                                    variant={"inline"}
                                    format={"MM/dd/yyyy"}
                                    value={contents_api.state.search.reviewed_from}
                                    label={strings.search_reviewed_from}
                                    onChange={value => {
                                        contents_api.update_search_state(draft => {
                                            draft.reviewed_from = value
                                        })
                                    }}
                                />
                            </Grid>
                            <Grid item xs={12} sm={6} md={3}>
                                <KeyboardDatePicker
                                    variant={"inline"}
                                    format={"MM/dd/yyyy"}
                                    value={contents_api.state.search.reviewed_to}
                                    label={strings.search_reviewed_to}
                                    onChange={value => {
                                        contents_api.update_search_state(draft => {
                                            draft.reviewed_to = value
                                        })
                                    }}
                                />
                            </Grid>
                            <Grid item xs={12}>
                                <Container disableGutters style={{display: "flex", height: "100%"}}>
                                    {!this.props.versions_api ? 
                                        <FormControl>

                                        <InputLabel id="Active_id" style={{alignSelf: "center"}}>{strings.search_active}</InputLabel>
                                        <Select
                                            labelId="Active_id"
                                            style={{alignSelf: "bottom"}}
                                            label={strings.search_active}
                                            value={contents_api.state.search.active}
                                            onChange={(event) => {
                                                contents_api.update_search_state(draft => {
                                                    draft.active = event.target.value as active_search_option
                                                })
                                            }}
                                        >
                                            <MenuItem value={"all"}>{strings.search_all}</MenuItem>
                                            <MenuItem value={"active"}>{strings.search_active_only}</MenuItem>
                                            <MenuItem value={"inactive"}>{strings.search_inactive}</MenuItem>
                                        </Select></FormControl> : <></>
                                    }
                                    <FormControl style={{marginLeft: "1em"}}>
                                        <InputLabel id="Duplicatable_id" style={{alignSelf: "center"}}>{strings.search_duplicatable}</InputLabel>
                                        <Select
                                            labelId="Duplicatable_id"
                                            style={{alignSelf: "bottom"}}
                                            label={strings.search_duplicatable}
                                            value={contents_api.state.search.duplicatable}
                                            onChange={(event) => {
                                                contents_api.update_search_state(draft => {
                                                    draft.duplicatable = event.target.value as "yes" | "no" | "all"
                                                })
                                            }}
                                        >
                                            <MenuItem value={"all"}>{strings.search_all}</MenuItem>
                                            <MenuItem value={"yes"}>{strings.search_duplicatable_only}</MenuItem>
                                            <MenuItem value={"no"}>{strings.search_not_duplicatable}</MenuItem>
                                        </Select>
                                    </FormControl>
                                </Container>
                            </Grid>
                            {metadata_api.state.metadata_types.map((metadata_type, idx) => {
                                return (
                                    <Grid item xs={12} sm={6} md={4} key={idx}>
                                        <Autocomplete
                                            multiple
                                            options={this.props.metadata_api.state
                                                .autocomplete_metadata
                                                    [metadata_type.name] || []}
                                            getOptionLabel={option => option.name}
                                            renderInput={(params) => (
                                                <TextField
                                                    {...params}
                                                    variant={"standard"}
                                                    label={metadata_type.name}
                                                    placeholder={metadata_type.name}
                                                />
                                            )}
                                            onChange={(_evt, values) => {
                                                contents_api.update_search_state(draft => {
                                                    draft.metadata[metadata_type.name] = values
                                                })
                                            }}
                                            onInputChange={(_, name) => {
                                                this.props.metadata_api
                                                    .update_autocomplete(
                                                        metadata_type, name
                                                    )
                                            }}
                                        />
                                    </Grid>
                                )
                            })}
                        </Grid>
                    </ExpansionPanelDetails>
                </ExpansionPanel>
                <DataGrid
                    columns={this.columns.concat(
                        Object.keys(this.props.metadata_api.state.show_columns)
                            .filter(key => this.props.metadata_api.state.show_columns[key])
                            .map(col_name => {
                                return {
                                    name: col_name,
                                    title: col_name,
                                }
                            })
                    )}
                    getCellValue={(row, col_name) => {
                        if (col_name == "filesize") {
                            return Number.isFinite(row["filesize"]) && row["filesize"] >= 0 ? prettyByte(row["filesize"]) : strings.file_size_unknown
                        } else if (col_name == "modified_on" || col_name == "reviewed_on") {
                            return moment(row[col_name]).format("M/D/YY h:mm a")
                        } else {
                            return row[col_name]
                        }
                            
                    }}
                    rows={contents_api.state.display_rows}
                >
                    <SortingState
                        sorting={this.props.contents_api.state.sorting}
                        onSortingChange={this.props.contents_api.set_sorting}
                        columnExtensions={this.columns.map(column => {
                            return {
                                columnName: column.name,
                                sortingEnabled: [
                                    "file_name", "title", "modified_on", "description",
                                    "published_year"
                                ].includes(column.name)
                            }
                        }).concat(this.props.metadata_api.state.metadata_types
                            .filter(metadata_type => this.props.metadata_api.state
                            .show_columns[metadata_type.name])
                            .map(metadata_type => {
                                return {
                                    columnName: metadata_type.name,
                                    sortingEnabled: false
                                }
                            })
                        )}
                    />
                    <PagingState
                        currentPage={this.props.contents_api.state.page}
                        onCurrentPageChange={this.props.contents_api.set_page}
                        pageSize={this.props.contents_api.state.page_size}
                        onPageSizeChange={n => {
                            this.props.contents_api.set_page_size(n)
                        }}
                    />
                    <SelectionState
                        selection={this.props.contents_api.state.selection}
                        onSelectionChange={this.props.contents_api.set_selection}
                        key={0}
                    />
                    <IntegratedSelection />
                    <CustomPaging totalCount={this.props.contents_api.state.total_count}/>
                    <Table columnExtensions={[{columnName: 'actions', width: 144}]}/>
                    <TableHeaderRow showSortingControls />
                    <TableSelection showSelectAll />
                    <PagingPanel pageSizes={this.props.contents_api.state.page_sizes} />
                </DataGrid>
            </>
        )
    }
}
