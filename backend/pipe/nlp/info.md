- Etapa 1 (curto prazo):
Continue com o modelo NER para detectar siglas, e use uma tool de normalização (como sua normalize_text) para expandi-las via dicionário.

- Etapa 2 (médio prazo):
Comece a coletar pares de treino “chunk original → chunk normalizado” automaticamente a partir das saídas do pipeline humano-no-loop (CopilotChat).
Depois de 1–2 mil exemplos revisados, você poderá treinar um modelo T5 customizado que aprenda a expandir contextualmente.

- Etapa 3 (longo prazo):
Unifique ambos (NER + T5) numa pipeline híbrida:
o NER garante onde expandir, e o T5 gera como expandir de forma natural e contextual.

| Nível                                | Solução               | Status recomendado |
| ------------------------------------ | --------------------- | ------------------ |
| MVP clínico funcional                | NER + Dicionário      | ✅ Já viável        |
| Versão científica / publicável       | Seq2Seq (T5)          | 🚧 Próxima etapa   |
| Produção robusta (hospital, empresa) | Híbrido NER + Seq2Seq | 🧩 Valuation Ebers |

Este guia resume os **comandos necessários** para treinamento do modelo de normalização de termos médicos em português PT.
