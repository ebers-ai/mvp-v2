import srsly
from spacy.tokens import DocBin
import spacy

nlp = spacy.blank("pt")  # idioma base português

def convert(jsonl_path, output_path):
    db = DocBin()
    for example in srsly.read_jsonl(jsonl_path):
        text = example["text"]
        doc = nlp.make_doc(text)
        ents = []
        for start, end, label in example["entities"]:
            span = doc.char_span(start, end, label=label)
            if span is None:
                print(f"[WARN] Span inválido em: {text[start:end]} | texto: {text}")
            else:
                ents.append(span)
        doc.ents = ents
        db.add(doc)
    db.to_disk(output_path)
    print(f"✅ Arquivo salvo em {output_path}")

# Converte datasets do normalizador
convert("pipe/nlp/train_normalizer.jsonl", "pipe/nlp/train_normalizer.spacy")
convert("pipe/nlp/dev_normalizer.jsonl", "pipe/nlp/dev_normalizer.spacy")
