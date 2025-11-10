import srsly
from collections import Counter

file_path = "pipe/nlp/train_normalizer.jsonl"
labels = Counter()

for example in srsly.read_jsonl(file_path):
    for _, _, label in example.get("entities", []):
        labels[label] += 1

print("\n=== RÓTULOS ENCONTRADOS ===")
for label, count in labels.most_common():
    print(f"{label:<30} {count}")
