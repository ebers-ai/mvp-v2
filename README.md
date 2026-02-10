# MVP-v2: Plataforma de Processamento Clínico
![FHIR](FHIR.jpeg)
Este projeto é uma plataforma para processamento, normalização e avaliação de dados clínicos, com backend em Python e frontend em Next.js.

## Estrutura do Projeto

## Como executar

1. Instale as dependências do backend:
   ```bash
   cd backend
   pip install -r requirements.txt
   ```
2. Inicie o servidor backend:
   ```bash
   python server.py
   # ou via langsmith
   langgraph dev 
   ```

## Objetivo

Automatizar o processamento, normalização e avaliação de textos clínicos, integrando modelos de NLP e recursos semânticos (SNOMED CT) para apoiar aplicações em saúde digital.

## Integração da Pipeline com FHIR

A pipeline localizada em `pipe/` realiza o processamento, normalização e extração de informações clínicas. Para integrar os resultados com uma estrutura FHIR (Fast Healthcare Interoperability Resources), siga as orientações abaixo:

### 1. Objetivo
Transformar os dados clínicos processados pela pipeline em recursos compatíveis com o padrão FHIR, facilitando a interoperabilidade com sistemas de saúde.

### 2. Passos para Integração

1. **Processamento do Texto Clínico**
   - Utilize os módulos do diretório `pipe/` (ex: `agent/`, `nlp/`, `workflow.py`) para processar o texto clínico bruto e gerar entidades estruturadas (diagnósticos, medicamentos, procedimentos, etc).

2. **Mapeamento para FHIR**
   - Crie funções ou scripts para converter as entidades extraídas em recursos FHIR, como:
     - `Patient` (paciente)
     - `Condition` (condição/diagnóstico)
     - `MedicationStatement` (uso de medicamentos)
     - `Procedure` (procedimentos realizados)
     - `Observation` (resultados laboratoriais, sinais vitais)
   - Utilize bibliotecas Python como [fhir.resources](https://pypi.org/project/fhir.resources/) para facilitar a criação dos objetos FHIR.

3. **Exemplo de Conversão**
```python
from fhir.resources.patient import Patient
from fhir.resources.condition import Condition
# ... outros recursos necessários

# Exemplo: criar um recurso Patient
patient = Patient.construct()
patient.id = "123"
patient.name = [{"family": "Nunes", "given": ["Paulo", "Barcelos"]}]
patient.gender = "male"
patient.birthDate = "1960-01-01"

# Exemplo: criar um recurso Condition
condition = Condition.construct()
condition.subject = {"reference": f"Patient/{patient.id}"}
condition.code = {"text": "Carcinoma urotelial de bexiga"}
condition.clinicalStatus = {"text": "active"}
```

4. **Exportação e Interoperabilidade**
   - Salve os recursos FHIR em formato JSON para integração com outros sistemas ou APIs FHIR.
   - Exemplo de exportação:
```python
import json
with open('patient_fhir.json', 'w') as f:
    f.write(patient.json())
```

### 3. Recomendações
- Consulte a documentação oficial do [FHIR](https://www.hl7.org/fhir/) para detalhes dos recursos.
- Utilize o diretório `labs/FHIR/` para experimentação e testes de integração.
- Adapte os scripts conforme a necessidade do seu fluxo clínico e dos dados extraídos pela pipeline.

## Contato

Para dúvidas ou sugestões, entre em contato com o time de desenvolvimento (51)99744-4949.
