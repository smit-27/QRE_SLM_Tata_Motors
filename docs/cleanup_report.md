# Repository Cleanup Report

## 1. Renamed & Reorganized Files

All renames were limited to `notebooks/` (exploratory Jupyter notebooks) so that zero runtime scripts, Python imports, or YAML paths were affected.

| Previous Path | New Path | Reason | References Updated | Verification |
|---|---|---|---|---|
| `notebooks/Language Model Build/` | `notebooks/language_model_build/` | Remove spaces; use lowercase `snake_case` | None existed | Verified directory exists and contains renamed `.ipynb` files |
| `notebooks/Language Model Build/Tata_motors_char_level_Bigram_model.ipynb` | `notebooks/language_model_build/char_level_bigram_model.ipynb` | Consistent lowercase `snake_case`, shorter name | None existed | Verified file exists |
| `notebooks/Language Model Build/Tata_motors_char_level_self_attention_model.ipynb` | `notebooks/language_model_build/char_level_self_attention_model.ipynb` | Consistent lowercase `snake_case`, shorter name | None existed | Verified file exists |
| `notebooks/Tokenization/` | `notebooks/tokenization/` | Consistent lowercase `snake_case` | None existed | Verified directory exists and contains renamed `.ipynb` files |
| `notebooks/Tokenization/Final_Tokenization_Text_File_Input.ipynb` | `notebooks/tokenization/final_tokenization_text_file_input.ipynb` | Consistent lowercase `snake_case` | None existed | Verified file exists |
| `notebooks/Tokenization/GPT_Style_Tokenizer_tiktoken_Text_File_Input.ipynb` | `notebooks/tokenization/gpt_style_tokenizer_tiktoken.ipynb` | Consistent lowercase `snake_case`, remove redundant suffix | None existed | Verified file exists |
| `notebooks/Tokenization/Regex_PreTokenization_Text_File_Input.ipynb` | `notebooks/tokenization/regex_pretokenization.ipynb` | Consistent lowercase `snake_case`, remove redundant suffix | None existed | Verified file exists |
| `notebooks/Tokenization/Self_Implemented_BPE_Tokenizer_Text_File_Input.ipynb` | `notebooks/tokenization/self_implemented_bpe_tokenizer.ipynb` | Consistent lowercase `snake_case`, remove redundant suffix | None existed | Verified file exists |
| `notebooks/Tokenization/Tata_Motors_QRE_SLM_Tokenization_Learning.ipynb` | `notebooks/tokenization/qre_slm_tokenization_learning.ipynb` | Consistent lowercase `snake_case`, shorter name | None existed | Verified file exists |

## 2. Deleted Files

| Deleted Path | Reason | Reference Check |
|---|---|---|
| `docs/.gitkeep` | `docs/` now contains tracked documentation and manifest files (`data_manifest.md`, audit reports); placeholder is no longer needed | Searched entire repo; zero references found |

## 3. Retained Files & Directories (Verified Needed or Untouched)
- `data/manual/everyspec/.gitkeep` and `data/manual/unece/.gitkeep`: Retained so empty manual-PDF drop directories remain tracked in Git.
- `curator_benchmark/qre_eval.example.jsonl`: Retained as the required benchmark schema template.
- `compress_raw_text.py`, `prepare_corpus.py`: Retained at root (used for preparing flat `data/processed/input.txt` and `input_40mb.txt` for notebooks).
- `data/raw/`, `data/processed/`, `docs/harvest_*.log`, `models/tokenizers/`: Gitignored local data/model/log artifacts; retained untouched.
