# Version-diff examples

`fixwitness version-diff FILE.py:f --before "python=3.8 pandas==1.0.3 numpy<1.24" --after "python=3.11 pandas==1.5.3 numpy<2"`
runs the same function under two library environments on generated inputs. Any output difference is a
finding, with the smallest differing input. Environments are cached virtualenvs (uv if installed, else venv + pip).
Zero-row inputs are skipped, because old library versions often crash on an empty frame, which is noise.
