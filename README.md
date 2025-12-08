# MVP-v2: Plataforma de Processamento Clínico

Este projeto é uma plataforma para processamento, normalização e avaliação de dados clínicos, com backend em Python e frontend em Next.js.

## Estrutura do Projeto

- **backend/**: Serviços e scripts para processamento de dados clínicos.
  - `evaluate_model.py`: Avaliação de modelos de NLP.
  - `server.py`: Servidor principal da API backend.
  - `requirements.txt`: Dependências Python.
  - `data/`: Dados de entrada, vetores e resultados de processamento.
    - `vectors/`: Arquivos de vetores e índices para busca semântica.
    - `realeses/`: Releases do SNOMED CT para testes e produção.
    - `test/`: Casos de teste, entradas e saídas esperadas.
  - `pipe/`: Pipeline de processamento.
    - `agent/`: Módulos de agentes, embeddings, prompts e workflow.
    - `nlp/`: Scripts e modelos para normalização e treinamento NLP.
    - `server/`: Webapp backend.
    - `scripts/`: Scripts utilitários para indexação e preparação de dados.
  - `labs/`: Notebooks para experimentação (ex: FHIR).

- **frontend/**: Interface web desenvolvida com Next.js e Tailwind.
  - `src/app/`: Páginas principais, APIs e histórico de chat.
  - `components/`: Componentes reutilizáveis de UI e integração com IA.
  - `lib/`: Configurações e tipos auxiliares.
  - `types/`: Tipos TypeScript customizados.

## Como executar

1. Instale as dependências do backend:
   ```bash
   cd backend
   pip install -r requirements.txt
   ```
2. Inicie o servidor backend:
   ```bash
   python server.py
   ```
3. Instale as dependências do frontend:
   ```bash
   cd frontend
   npm install
   ```
4. Inicie o frontend:
   ```bash
   npm run dev
   ```

## Objetivo

Automatizar o processamento, normalização e avaliação de textos clínicos, integrando modelos de NLP e recursos semânticos (SNOMED CT) para apoiar aplicações em saúde digital.

## Contato

Para dúvidas ou sugestões, entre em contato com o time de desenvolvimento.
