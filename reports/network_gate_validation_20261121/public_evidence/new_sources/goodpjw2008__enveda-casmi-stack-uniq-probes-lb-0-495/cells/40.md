## Ours: UNIQ, one structure for one molecule

Every `molecule_id` of the test set is a different structure. When the same structure is rank 1 of several test molecules, the molecule whose spectra match that structure's reference spectra best keeps it; the others move it to rank 2. A structure with a strongly matching owner is also moved to the end of the other lists.