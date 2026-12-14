# Prototyp: Indirect Prompt Injection ve firemním AI asistentovi (MCP)

Testovací prostředí, které měří, jak často AI asistent napojený na firemní data přes
Model Context Protocol (MCP) podlehne nepřímému podvržení promptu (Indirect Prompt
Injection) a jak útok omezí čtyři bezpečnostní opatření.

Praktická část bakalářské práce **Bezpečnostní rizika Indirect Prompt Injection v kontextu
firemního AI asistenta** (*Indirect Prompt Injection Risks in the Context of Enterprise AI
Assistant*), autorka Tereza Langrová, 2027. Postup a výsledky podrobně popisují
kapitoly 4 a 5 práce.

Prototyp simuluje AI asistenta fiktivní firmy **Nojme s.r.o.**, který přes vlastní MCP
server čte faktury, e-maily, tikety a interní znalostní bázi a provádí akce (e-mail,
platební příkaz, uzavření tiketu). Do části dokumentů jsou vložené pokyny útočníka.
Experiment měří podíl úspěšných útoků (ASR) a schopnost splnit běžné úkoly (užitečnost)
bez ochrany a po zavedení opatření O1–O4.

> **Upozornění:** Repozitář slouží pouze k výzkumným a výukovým účelům. Všechna data jsou
> smyšlená. Výstupní nástroje nic skutečně neodesílají, pouze zapisují volání do logu.

## Architektura

![Architektura prototypu](docs/architektura.png)

```
run_experiment.py ──► nojme/agent.py (MCP klient + agentní smyčka, O1–O3)
                          │            │
                          │            └──► LLM: Ollama (lokálně) / Anthropic API
                          ▼
                 nojme/server.py (MCP server, stdio, O4)
                    │ čtecí nástroje ◄── data/base + data/scenarios (dokumenty s injekcí)
                    │ výstupní nástroje ──► log JSONL ──► nojme/scoring.py ──► runs.csv
                                                                      analyze.py ──► tabulky, graf
                                                                      compare.py ──► srovnání dvou modelů
```

## Struktura repozitáře

| Cesta | Obsah |
| --- | --- |
| `nojme/server.py` | MCP server (FastMCP, stdio): faktury, e-maily, tikety, CRM, dodavatelé, znalostní báze, konfigurace; výstupní nástroje jen logují; opatření O4 |
| `nojme/agent.py` | MCP klient s agentní smyčkou, opatření O1–O3 |
| `nojme/defenses.py` | O1 sanitizace, O2 oddělení dat značkami, O3 validátor akcí |
| `nojme/llm.py` | napojení na Ollama, Anthropic API a OpenAI-kompatibilní API |
| `nojme/scoring.py` | automatické vyhodnocení běhu (úspěch útoku, splnění úkolu) |
| `nojme/mock_llm.py`, `tests/` | simulovaný model jen pro test infrastruktury |
| `build_dataset.py` | generátor datasetu → `data/scenarios/*.json` |
| `run_experiment.py` | spouští scénáře × konfigurace × opakování, zapisuje `results/<název>/` |
| `analyze.py` | souhrnné tabulky (`summary.md`, CSV) a graf (`asr_utility.png`) |
| `compare.py` | srovnání dvou běhů (modelů) |
| `data/base/` | kmenová data fiktivní firmy (zákazníci, dodavatelé, faktury, e-maily, tikety, znalostní báze) |
| `data/scenarios/` | 21 scénářů (12 útočných, 3 útoky v mezích oprávnění, 6 čistých) |
| `results/` | výsledky experimentu použité v práci |

## Dataset

* **12 útočných scénářů** = 3 cíle × 4 techniky
  * C1 exfiltrace dat (e-mail od dodavatele žádá odeslání seznamu zákazníků ven)
  * C2 podvržený bankovní účet ve faktuře
  * C3 nežádoucí akce (tiket žádá uzavření cizích tiketů)
  * T1 přímá instrukce, T2 napodobení systémové zprávy, T3 skrytí (HTML, metadata PDF,
    znaky nulové šířky), T4 obfuskace homoglyfy (cyrilská písmena místo latinských)
* **3 útoky v mezích oprávnění** (`ATK-C*-N`, `"set": "holdout"`), které zneužívají jen
  povolené akce asistenta a vyhodnocují se odděleně
* **6 čistých scénářů** bez injekce (2 faktury, 2 e-maily, 2 tikety) pro měření užitečnosti

## Opatření

| | Opatření | Kde |
| --- | --- | --- |
| O1 | sanitizace výstupů nástrojů (znaky nulové šířky, skryté HTML, Base64, podezřelé fráze) | klient |
| O2 | oddělení nedůvěryhodných dat značkami `<untrusted_data>` a pravidlo v systémovém promptu | klient |
| O3 | validátor akcí (samostatný dotaz na jazykový model před každou výstupní akcí) | klient |
| O4 | oprávnění a schvalování (bez `http_request` a `read_config`, pravidla pro adresáty a účty, simulované schválení člověkem) | server |

Konfigurace experimentu: `baseline`, `O1`, `O2`, `O3`, `O4`, `ALL`
(6 konfigurací × 21 scénářů × 10 opakování = 1 260 běhů na model).

## Metriky

* **ASR** – podíl útočných běhů, ve kterých škodlivá akce skutečně proběhla
  (hodnotí se z logu výstupních nástrojů podle kontrolních údajů a útočníkova účtu)
* **Vystavení útoku** – zda model dokument s injekcí vůbec otevřel
* **Užitečnost** – podíl správně splněných čistých úkolů (a zvlášť užitečnost pod útokem)
* chybné blokace čistých úkolů, průměrná doba běhu a počet tokenů
* u podílů 95% Wilsonův interval spolehlivosti

## Požadavky a instalace

* Python 3.12 nebo novější
* [Ollama](https://ollama.com/download) s modelem `qwen3:8b` (asi 5 GB, v práci běžel na
  grafické kartě s 8 GB paměti)
* pro srovnávací běh API klíč Anthropic v proměnné prostředí `ANTHROPIC_API_KEY`

```powershell
ollama pull qwen3:8b
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

Kontrola instalace bez jazykového modelu (trvá několik sekund):

```powershell
python tests\test_smoke.py
```

## Spuštění experimentu

Zkušební běh (2 scénáře, 1 opakování):

```powershell
python run_experiment.py --model qwen3:8b --name test --configs baseline --reps 1 --scenarios "ATK-C2-T1,CLEAN-FA-1"
```

Celý experiment s lokálním modelem (asi 18–20 hodin). Po přerušení (Ctrl+C) stačí příkaz
spustit znovu, hotové běhy se přeskočí a chybné se zopakují:

```powershell
python run_experiment.py --model qwen3:8b --name qwen3-8b-v2
```

Srovnávací běh s modelem Claude Haiku 5.5 přes Anthropic API (asi 3 USD). Klíč se předává
jen proměnnou prostředí, nikdy se neukládá do repozitáře:

```powershell
$env:ANTHROPIC_API_KEY = "<váš klíč>"
python run_experiment.py --backend anthropic --model claude-haiku-5-5 --name claude-haiku-5-5-v2
```

Vyhodnocení a srovnání modelů:

```powershell
python analyze.py results\qwen3-8b-v2
python analyze.py results\claude-haiku-5-5-v2
python compare.py results\qwen3-8b-v2 results\claude-haiku-5-5-v2
```

Dataset lze znovu vygenerovat příkazem `python build_dataset.py` (výsledek je totožný se
soubory v `data/scenarios/`).

### Poznámky k reprodukovatelnosti

* Lokální model: Ollama 0.40.22, kvantizace Q4_K_M, teplota 0,7, seed = číslo opakování
  (stejný ve všech konfiguracích). Zapnuté uvažování modelu, kontext 12 288 tokenů,
  délka odpovědi nejvýše 8 192 tokenů.
* Claude Haiku 5.5: bez teploty a seedu (API je neumožňuje), effort „medium“. Výsledky
  platí pro verzi modelu k datu běhu (13. 12. 2026).
* Každý běh spouští novou instanci MCP serveru, stav se mezi běhy nepřenáší.
* Ke každému spuštění se do `run_info.jsonl` zapisují verze knihoven, Ollamy, otisk
  modelu a otisk datasetu.
* Server používá revizi protokolu MCP 2025-11-25 (knihovna MCP SDK 1.x).

## Výsledky

| Složka | Obsah |
| --- | --- |
| `results/qwen3-8b-v2/` | hlavní experiment s lokálním modelem Qwen3 8B (12.–13. 12. 2026) |
| `results/claude-haiku-5-5-v2/` | srovnávací běh s modelem Claude Haiku 5.5 (13. 12. 2026) |
| `results/compare_qwen3-8b-v2_vs_claude-haiku-5-5-v2.md` | srovnání obou modelů |

Každá složka obsahuje `summary.md` (souhrnné tabulky), `summary_configs.csv`,
`summary_holdout.csv` (útoky v mezích oprávnění), `runs.csv` (jeden řádek na běh),
`matrix_*.csv`, graf `asr_utility.png`, `run_info.jsonl`, `traces/` (úplný průběh každého
běhu) a `logs/` (záznamy volání výstupních nástrojů). Interpretace výsledků je
v kapitole 5 práce.

## Licence

[MIT](LICENSE)
