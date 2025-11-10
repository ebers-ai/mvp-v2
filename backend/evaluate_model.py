import spacy
nlp = spacy.load("models/clinical_ner_model/model-last")

text = "Paciente apresenta LRA e ITU após internação na UTI."
doc = nlp(text)
for ent in doc.ents:
    print(ent.text, ent.label_)
