
### ALL 65 cases (3 sets): 35 bug cases, 30 controls
| tool | caught | false alarms | errors |
|---|---|---|---|
| sqlglot_diff | 35/35 | 27/30 | 0 |
| sqlglot_canonical | 35/35 | 26/30 | 0 |
| multiset_generic | 27/35 | 3/30 | 2 |
| multiset_edge | 31/35 | 3/30 | 2 |
| datacompy_generic | 26/35 | 4/30 | 2 |
| datacompy_edge | 31/35 | 5/30 | 2 |
| reladiff_generic | 21/35 | 2/30 | 9 |
| reladiff_edge | 25/35 | 2/30 | 11 |
| sqlmesh_generic | 20/35 | 1/30 | 10 |
| sqlmesh_edge | 24/35 | 1/30 | 10 |
| fixwitness | 33/35 | 2/30 | 2 |

### market23: 16 bug cases, 12 controls
| tool | caught | false alarms | errors |
|---|---|---|---|
| sqlglot_diff | 16/16 | 10/12 | 0 |
| sqlglot_canonical | 16/16 | 10/12 | 0 |
| multiset_generic | 16/16 | 2/12 | 0 |
| multiset_edge | 16/16 | 2/12 | 0 |
| datacompy_generic | 15/16 | 3/12 | 0 |
| datacompy_edge | 15/16 | 3/12 | 0 |
| reladiff_generic | 14/16 | 2/12 | 2 |
| reladiff_edge | 14/16 | 2/12 | 2 |
| sqlmesh_generic | 13/16 | 1/12 | 3 |
| sqlmesh_edge | 13/16 | 1/12 | 3 |
| fixwitness | 16/16 | 1/12 | 0 |

### documented_extra: 13 bug cases, 12 controls
| tool | caught | false alarms | errors |
|---|---|---|---|
| sqlglot_diff | 13/13 | 11/12 | 0 |
| sqlglot_canonical | 13/13 | 10/12 | 0 |
| multiset_generic | 7/13 | 0/12 | 2 |
| multiset_edge | 11/13 | 0/12 | 2 |
| datacompy_generic | 7/13 | 0/12 | 2 |
| datacompy_edge | 11/13 | 0/12 | 2 |
| reladiff_generic | 4/13 | 0/12 | 5 |
| reladiff_edge | 8/13 | 0/12 | 5 |
| sqlmesh_generic | 4/13 | 0/12 | 5 |
| sqlmesh_edge | 8/13 | 0/12 | 5 |
| fixwitness | 12/13 | 0/12 | 2 |

### fresh_set: 6 bug cases, 6 controls
| tool | caught | false alarms | errors |
|---|---|---|---|
| sqlglot_diff | 6/6 | 6/6 | 0 |
| sqlglot_canonical | 6/6 | 6/6 | 0 |
| multiset_generic | 4/6 | 1/6 | 0 |
| multiset_edge | 4/6 | 1/6 | 0 |
| datacompy_generic | 4/6 | 1/6 | 0 |
| datacompy_edge | 5/6 | 2/6 | 0 |
| reladiff_generic | 3/6 | 0/6 | 2 |
| reladiff_edge | 3/6 | 0/6 | 4 |
| sqlmesh_generic | 3/6 | 0/6 | 2 |
| sqlmesh_edge | 3/6 | 0/6 | 2 |
| fixwitness | 5/6 | 1/6 | 0 |

### Cases where tools disagree with the label (per tool)
- sqlglot_diff: M01c(FA), M03c(FA), M04c(FA), M05c(FA), M07c(FA), M08c(FA), M15c(FA), M17c(FA), M18c(FA), M23c(FA), E01c(FA), E02c(FA), E04c(FA), E05c(FA), E06c(FA), E07c(FA), E08c(FA), E10c(FA), E11c(FA), E12c(FA), E13c(FA), F01c(FA), F02c(FA), F03c(FA), F04c(FA), F05c(FA), F06c(FA)
- sqlglot_canonical: M04c(FA), M05c(FA), M07c(FA), M08c(FA), M13c(FA), M14c(FA), M15c(FA), M17c(FA), M18c(FA), M23c(FA), E01c(FA), E02c(FA), E04c(FA), E05c(FA), E06c(FA), E07c(FA), E08c(FA), E10c(FA), E11c(FA), E12c(FA), F01c(FA), F02c(FA), F03c(FA), F04c(FA), F05c(FA), F06c(FA)
- multiset_generic: M07c(FA), M18c(FA), E01(miss), E03(miss), E04(miss), E05(miss), E06(miss), E07(miss), F02(miss), F04(miss), F05c(FA)
- multiset_edge: M07c(FA), M18c(FA), E01(miss), E03(miss), F02(miss), F04(miss), F05c(FA)
- datacompy_generic: M07c(FA), M13(miss), M18c(FA), M23c(FA), E01(miss), E03(miss), E04(miss), E05(miss), E06(miss), E07(miss), F02(miss), F04(miss), F05c(FA)
- datacompy_edge: M07c(FA), M13(miss), M18c(FA), M23c(FA), E01(miss), E03(miss), F02c(FA), F04(miss), F05c(FA)
- reladiff_generic: M07c(FA), M13(miss), M18c(FA), M23(miss), E01(miss), E03(miss), E04(miss), E05(miss), E06(miss), E07(miss), E11(miss), E12(miss), E13(miss), F02(miss), F04(miss), F05(miss)
- reladiff_edge: M07c(FA), M13(miss), M18c(FA), M23(miss), E01(miss), E03(miss), E11(miss), E12(miss), E13(miss), F02(miss), F04(miss), F05(miss)
- sqlmesh_generic: M07c(FA), M13(miss), M18(miss), M23(miss), E01(miss), E03(miss), E04(miss), E05(miss), E06(miss), E07(miss), E11(miss), E12(miss), E13(miss), F02(miss), F04(miss), F05(miss)
- sqlmesh_edge: M07c(FA), M13(miss), M18(miss), M23(miss), E01(miss), E03(miss), E11(miss), E12(miss), E13(miss), F02(miss), F04(miss), F05(miss)
- fixwitness: M18c(FA), E01(miss), F04(miss), F05c(FA)
