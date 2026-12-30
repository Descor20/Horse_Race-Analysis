# Horse Race Analysis

## Description

This project is a pure research project focused on the analysis of horse races.  
The goal is to explore & study races data and extract an prediction value from it.

## Architecture
### Project architecture

The project will be composed of multiple layer of code.  
```mermaid
flowchart LR
    subgraph WEB["Internet"]
        EXT_API["API-turfinfo"]
    end

    subgraph scripts["<b>Scripts</b>"]
        extract["Data Extraction Notebook"]
        main["Main Notebook (the analysis)"]
    end
    
    subgraph DATA["<b>Data Storage</b>"]
        csv["Race Detail (in a csv)"]
        json["Horse Detail (in a json)"]
    end
    
    ["<b></b>"]
```

### File architecture

The project will follow a specific file architecture.

```shell
.
├── data
│   └── ...
├── src # The folder that contains all module scripts
│   └── ... # The folder of a module
│       ├── __init__.py
│       └── ... # The module files
├── README.md
├── data_extraction.ipynb
└── main.ipynb # This file is suceptible to change
```

## Getting Started

### Dependencies

No dependencies are yet asked

### Executing program

To run the program, you first have to install the python packages.  
To do that, run the following command.
```shell
uv sync
```
(This is not yet activated)

Then you can launch the jupyter lab.
```shell
jupyter notebook
```

Once, you are in the lab, open both notebooks and interact with them.

## Help

If anything is broken or should be updated, please open an issue on the github project.
Same thing if you have a question on the project.


## Authors

ex. [@KylianDrif](https://www.linkedin.com/in/kylian-drif)

## Version History

* 0.1
    * In developement
