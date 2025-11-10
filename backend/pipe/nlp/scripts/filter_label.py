import srsly

INPUTS = [
    "pipe/nlp/train_normalizer.jsonl",
    "pipe/nlp/dev_normalizer.jsonl",
]
ALLOWED = {"SIGLA_MEDICA", "EXAME_IMAGEM", "EXAME_LAB", "MEDICAMENTO"}

for path in INPUTS:
    output = path.replace(".jsonl", "_simplificado.jsonl")
    count = 0
    with open(output, "w") as out:
        for example in srsly.read_jsonl(path):
            new_ents = [ent for ent in example["entities"] if ent[2] in ALLOWED]
            if new_ents:
                example["entities"] = new_ents
                srsly.write_jsonl(output, [example], append=True)
                count += 1
    print(f"✅ {output} salvo ({count} exemplos mantidos)")
