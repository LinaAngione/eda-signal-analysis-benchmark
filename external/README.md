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

Clone the official repository:

```powershell
git clone https://github.com/ledalab/ledalab.git external/ledalab
```

The main MATLAB entry point should then be available as
`external/ledalab/Ledalab.m`.

## SparsEDA

Clone the authors' repository:

```powershell
git clone https://github.com/fhernandogallego/sparsEDA.git external/sparsEDA
```

The main MATLAB implementation should then be available as
`external/sparsEDA/sparsEDA.m`.

Do not commit downloaded tool sources or generated files from this directory.
