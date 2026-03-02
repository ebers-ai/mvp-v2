import { ClinicalData } from "@/types/clinical";

export const mockClinicalData: ClinicalData = {
  clinical_text_raw:
    "Paciente João Silva, 58 anos, sexo masculino. CPF 123.456.789-00. Procurou atendimento em 15/01/2024 com queixa de dor torácica há 3 dias, irradiando para membro superior esquerdo. Refere dispneia aos esforços moderados. Nega tabagismo. HAS diagnosticada há 10 anos, em uso de Losartana 50mg 1x/dia. DM2 diagnosticada há 5 anos, em uso de Metformina 850mg 2x/dia. Exame físico: PA 150/95 mmHg, FC 88 bpm, FR 18 irpm, SpO2 96%. Ausculta cardíaca: bulhas rítmicas, sem sopros. Ausculta pulmonar: MV presente bilateralmente, sem RA. ECG: ritmo sinusal, sem alterações agudas. Solicitado troponina, hemograma e perfil lipídico.",
  clinical_text:
    "Paciente [NOME_REDACTED], [IDADE] anos, sexo masculino. CPF [CPF_REDACTED]. Procurou atendimento em [DATA_REDACTED] com queixa de dor torácica há 3 dias, irradiando para membro superior esquerdo. Refere dispneia aos esforços moderados. Nega tabagismo. HAS diagnosticada há 10 anos, em uso de Losartana 50mg 1x/dia. DM2 diagnosticada há 5 anos, em uso de Metformina 850mg 2x/dia. Exame físico: PA 150/95 mmHg, FC 88 bpm, FR 18 irpm, SpO2 96%. Ausculta cardíaca: bulhas rítmicas, sem sopros. Ausculta pulmonar: MV presente bilateralmente, sem RA. ECG: ritmo sinusal, sem alterações agudas. Solicitado troponina, hemograma e perfil lipídico.",
  blocos: [
    {
      titulo_detectado: "Queixa principal e HDA",
      linhas: [
        "Procurou atendimento com queixa de dor torácica há 3 dias.",
        "Refere dispneia aos esforços moderados.",
      ],
    },
    {
      titulo_detectado: "Antecedentes e medicações",
      linhas: [
        "HAS diagnosticada há 10 anos, em uso de Losartana 50mg 1x/dia.",
        "DM2 diagnosticada há 5 anos, em uso de Metformina 850mg 2x/dia.",
      ],
    },
    {
      titulo_detectado: "Exame físico e complementares",
      linhas: [
        "PA 150/95 mmHg, FC 88 bpm, FR 18 irpm, SpO2 96%.",
        "ECG: ritmo sinusal, sem alterações agudas.",
      ],
    },
  ],
  chunks: [
    {
      id: 0,
      raw: "Procurou atendimento em 15/01/2024 com queixa de dor torácica há 3 dias, irradiando para membro superior esquerdo. Refere dispneia aos esforços moderados. Nega tabagismo.",
      anon: "Procurou atendimento em [DATA_REDACTED] com queixa de dor torácica há 3 dias, irradiando para membro superior esquerdo. Refere dispneia aos esforços moderados. Nega tabagismo.",
      normalized:
        "Dor torácica com 3 dias de evolução, com irradiação para membro superior esquerdo. Dispneia aos esforços moderados. Tabagismo negado.",
      clinical_category: "Queixa Principal / HDA",
      concepts_text: "dor torácica; irradiação MSE; dispneia de esforço; tabagismo negado",
      primary_snomed: {
        code: "29857009",
        display: "Chest pain",
        system: "http://snomed.info/sct",
      },
      fhir_structured: {
        resourceType: "Condition",
        code: {
          coding: [
            {
              system: "http://snomed.info/sct",
              code: "29857009",
              display: "Chest pain",
            },
          ],
        },
        clinicalStatus: "active",
        onsetString: "3 dias",
      },
      status: "snomed_coded",
      error: null,
    },
    {
      id: 1,
      raw: "HAS diagnosticada há 10 anos, em uso de Losartana 50mg 1x/dia. DM2 diagnosticada há 5 anos, em uso de Metformina 850mg 2x/dia.",
      anon: "HAS diagnosticada há 10 anos, em uso de Losartana 50mg 1x/dia. DM2 diagnosticada há 5 anos, em uso de Metformina 850mg 2x/dia.",
      normalized:
        "Hipertensão arterial sistêmica há 10 anos. Medicação: Losartana 50mg 1x/dia. Diabetes mellitus tipo 2 há 5 anos. Medicação: Metformina 850mg 2x/dia.",
      clinical_category: "Antecedentes / Medicações",
      concepts_text:
        "hipertensão arterial; losartana; diabetes mellitus tipo 2; metformina",
      primary_snomed: {
        code: "38341003",
        display: "Hypertensive disorder",
        system: "http://snomed.info/sct",
      },
      fhir_structured: {
        resourceType: "Condition",
        code: {
          coding: [
            {
              system: "http://snomed.info/sct",
              code: "38341003",
              display: "Hypertensive disorder",
            },
          ],
        },
        clinicalStatus: "active",
        onsetString: "10 anos",
      },
      status: "snomed_coded",
      error: null,
    },
    {
      id: 2,
      raw: "Exame físico: PA 150/95 mmHg, FC 88 bpm, FR 18 irpm, SpO2 96%. Ausculta cardíaca: bulhas rítmicas, sem sopros. Ausculta pulmonar: MV presente bilateralmente, sem RA. ECG: ritmo sinusal, sem alterações agudas. Solicitado troponina, hemograma e perfil lipídico.",
      anon: "Exame físico: PA 150/95 mmHg, FC 88 bpm, FR 18 irpm, SpO2 96%. Ausculta cardíaca: bulhas rítmicas, sem sopros. Ausculta pulmonar: MV presente bilateralmente, sem RA. ECG: ritmo sinusal, sem alterações agudas. Solicitado troponina, hemograma e perfil lipídico.",
      normalized:
        "Sinais vitais: PA 150/95 mmHg, FC 88 bpm, FR 18 irpm, SpO2 96%. Ausculta cardíaca normal. Ausculta pulmonar sem alterações. ECG com ritmo sinusal normal. Exames solicitados: troponina, hemograma, perfil lipídico.",
      clinical_category: "Exame Físico / Complementares",
      concepts_text:
        "pressão arterial elevada; frequência cardíaca; saturação O2; ECG normal; troponina",
      primary_snomed: {
        code: "271649006",
        display: "Systolic blood pressure",
        system: "http://snomed.info/sct",
      },
      fhir_structured: {
        resourceType: "Observation",
        code: {
          coding: [
            {
              system: "http://snomed.info/sct",
              code: "271649006",
              display: "Systolic blood pressure",
            },
          ],
        },
        valueQuantity: {
          value: 150,
          unit: "mmHg",
        },
        status: "final",
      },
      status: "categorized",
      error: null,
    },
  ],
};
