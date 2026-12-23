"""One's own model in one press: the engine and the model downloaded, started and checked.

hardware.py   what this computer has: cards, memory, disks
engines.py    which file of an engine's release runs here, and the engines already installed
models.py     the table of models, what fits this computer, a search on Hugging Face
downloads.py  a download that goes on after a break, its SHA-256, unpacking within a folder
gguf.py       what a model file says of itself, and whether it lacks its table of word pairs
store.py      the folder where Ollama keeps what the app had it fetch
belongings.py moving and deleting the files the app brought, and no others
setup.py      the whole job: what will be downloaded and where, its state across restarts, the profile
trial.py      the started server: a word back, a tool called, its speed; and why one did not start

models.json and engines.json are pinned: the page names sizes without asking any site, and what is
downloaded is exactly what was tried. scripts/own_model_tables.py refreshes both."""
