# External tools

This directory contains third-party tools required by some benchmark
pipelines. Their source files are intentionally excluded from this repository.
Download each tool from its official source and place it in the directory
shown below.

## EDArt

1. Download `EDArt_python.zip` from the official Zenodo record:
   <https://zenodo.org/records/17422490>
2. Extract the Python files so that this path exists:
   `external/EDArt_python/EDArt.py`.

The current dataset-generation scripts expect this exact location. When using
EDArt in research, cite the paper specified in the Zenodo record.

## Ledalab

The default pipeline is configured for Ledalab 3.49. Place its MATLAB files
so that the entry point is available at
`external/ledalab-349/ledalab-349/Ledalab.m` (relative to the project root).
The inner `ledalab-349` directory must contain `Ledalab.m` and the other
Ledalab files. If your installation uses a different directory, pass the
directory containing `Ledalab.m` with `--ledalab-directory` to the Ledalab
pipeline or benchmark command.

## SparsEDA

Clone the authors' repository:

```powershell
git clone https://github.com/fhernandogallego/sparsEDA.git external/sparsEDA
```

The main MATLAB implementation should then be available as
`external/sparsEDA/sparsEDA.m`.

Do not commit downloaded tool sources or generated files from this directory.
