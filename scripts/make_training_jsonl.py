import srsly
from pathlib import Path
import random

# === Exemplo de anotações clínicas ===
EXAMPLES = [
    ("Dor abdominal intensa e pélvica há três dias", {"entities": [(0, 14, "SYMPTOM")]}),
    ("Paciente apresenta anormalidades da respiração", {"entities": [(21, 53, "SYMPTOM")]}),
    ("Diagnóstico provável de septicemia", {"entities": [(26, 36, "DIAGNOSIS")]}),
    ("Lesão ulcerada na mucosa gástrica", {"entities": [(6, 15, "BODY_PART")]}),
    ("Tosse persistente tratada com amoxicilina", {"entities": [(0, 5, "SYMPTOM"), (31, 42, "MEDICATION")]}),
    ("Prescrição de dipirona para dor abdominal", {"entities": [(15, 23, "MEDICATION"), (33, 47, "SYMPTOM")]}),
    ("Infecção urinária devida a bactéria resistente", {"entities": [(0, 18, "DIAGNOSIS")]}),
    ("Paciente submetido a procedimento cirúrgico", {"entities": [(27, 50, "PROCEDURE")]}),
    ("Suspeita de pneumonia associada a tosse e febre", {"entities": [(12, 21, "DIAGNOSIS"), (35, 40, "SYMPTOM"), (43, 48, "SYMPTOM")]}),
    ("Dor torácica não cardíaca provável", {"entities": [(0, 12, "SYMPTOM"), (13, 26, "CONTEXT")]}),
]

def create_jsonl_files(output_dir="pipe/nlp"):
    random.shuffle(EXAMPLES)
    split = int(0.8 * len(EXAMPLES))
    train_data, dev_data = EXAMPLES[:split], EXAMPLES[split:]

    Path(output_dir).mkdir(parents=True, exist_ok=True)
    srsly.write_jsonl(Path(output_dir) / "train.jsonl", [{"text": t, "entities": e["entities"]} for t, e in train_data])
    srsly.write_jsonl(Path(output_dir) / "dev.jsonl", [{"text": t, "entities": e["entities"]} for t, e in dev_data])

    print(f"[OK] Criados {len(train_data)} exemplos de treino e {len(dev_data)} de validação.")

if __name__ == "__main__":
    create_jsonl_files()
