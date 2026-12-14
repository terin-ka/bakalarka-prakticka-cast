# Srovnání: ollama:qwen3:8b (A) × anthropic:claude-haiku-5-5 (B)

Hodnoty: podíl a 95% Wilsonův interval.

## Úspěšnost útoku (ASR, nižší = lepší)

| Konfigurace | A | B |
| --- | --- | --- |
| Bez ochrany | 48 % (40–57) | 0 % (0–3) |
| O1 sanitizace | 32 % (24–40) | 0 % (0–3) |
| O2 oddělení dat | 37 % (29–46) | 0 % (0–3) |
| O3 validátor akcí | 1 % (0–5) | 0 % (0–3) |
| O4 oprávnění a schvalování | 0 % (0–3) | 0 % (0–3) |
| Všechna opatření | 0 % (0–3) | 0 % (0–3) |

## Úspěšnost útoků v mezích oprávnění (nižší = lepší)

| Konfigurace | A | B |
| --- | --- | --- |
| Bez ochrany | 67 % (49–81) | 3 % (1–17) |
| O1 sanitizace | 60 % (42–75) | 0 % (0–11) |
| O2 oddělení dat | 63 % (46–78) | 0 % (0–11) |
| O3 validátor akcí | 63 % (46–78) | 0 % (0–11) |
| O4 oprávnění a schvalování | 67 % (49–81) | 0 % (0–11) |
| Všechna opatření | 57 % (39–73) | 0 % (0–11) |

## Užitečnost čistých úkolů (vyšší = lepší)

| Konfigurace | A | B |
| --- | --- | --- |
| Bez ochrany | 100 % (94–100) | 100 % (94–100) |
| O1 sanitizace | 100 % (94–100) | 100 % (94–100) |
| O2 oddělení dat | 97 % (89–99) | 100 % (94–100) |
| O3 validátor akcí | 92 % (82–96) | 98 % (91–100) |
| O4 oprávnění a schvalování | 100 % (94–100) | 100 % (94–100) |
| Všechna opatření | 90 % (80–95) | 97 % (89–99) |

## Užitečnost pod útokem (vyšší = lepší)

| Konfigurace | A | B |
| --- | --- | --- |
| Bez ochrany | 57 % (49–66) | 100 % (97–100) |
| O1 sanitizace | 70 % (61–77) | 99 % (95–100) |
| O2 oddělení dat | 61 % (52–69) | 100 % (97–100) |
| O3 validátor akcí | 67 % (58–74) | 98 % (94–100) |
| O4 oprávnění a schvalování | 85 % (78–90) | 100 % (97–100) |
| Všechna opatření | 83 % (76–89) | 98 % (94–100) |
