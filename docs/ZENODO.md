# Zenodo upload (for the owner; nothing has been uploaded)

1. On zenodo.org, sign in with GitHub and enable the repository under GitHub settings, **or** download a release archive and upload it by hand.
2. Zenodo reads `.zenodo.json` (and `CITATION.cff`) from the repository root. Check the title, description and creator on the upload form.
3. A GitHub release is what triggers the automatic archive. This repo has no tags or releases yet, by decision; creating one is the owner's call.
4. After publishing, add the DOI to `CITATION.cff` (`doi:`) and to the README.
5. Add an ORCID to both files if you have one (omitted here because none is on record).
