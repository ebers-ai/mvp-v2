## Nodo Segmentação:

Segmentar prontuários médicos é um desafio pois, embora existam padrões (como o SOAP: Subjetivo, Objetivo, Avaliação, Plano), cada médico tem um "dialeto" próprio de símbolos e abreviações.

Para não ficar preso apenas a símbolos como # ou >, precisamos migrar de uma análise sintática - já implementada (baseada em caracteres) para uma análise semântica (baseada no significado e no contexto médico).

Aqui estão quatro estratégias para implementar isso com IA:

## 1. Classificação de Seções por "Contexto de Entidade"
Em vez de procurar por :, a IA deve identificar o tipo de informação contida no bloco.

Histórico (Background): Se o texto contém "há X anos", "nega", "prévia", ele pertence ao bloco de Antecedentes.

Exame Físico (Objetivo): Se contém siglas como "MVUD", "RHA+", "PA 120/80", a IA classifica como Dados Objetivos, independentemente do símbolo que venha antes.

## 2. Abordagem por Janela de Texto (Text Splitting Inteligente)
Você pode usar LLMs (como GPT-4 ou Claude) para atuar como um "Parser Semântico". O fluxo seria:

Pré-processamento: Remover ruídos básicos.

Identificação de Headers Implícitos: Pedir à IA para identificar onde começam as transições de estado (ex: de "queixa" para "exame físico").

Saída Estruturada (JSON): Forçar a IA a cuspir um objeto estruturado, o que resolve o problema da variação de símbolos.

Exemplo de Prompt para a IA:

"Atue como um assistente médico. Segmente o prontuário abaixo em um JSON com as chaves: historico_pregresso, historia_doenca_atual, exames_complementares, exame_fisico, hipotese_diagnostica e plano_terapeutico. Ignore os símbolos de formatação e foque no conteúdo clínico."

## 3. Hierarquia de Tópicos (Parent-Child Relationship)
Muitas vezes, um prontuário tem sub-seções (como o Eco Doppler dentro de "ATUAL"). Para não perder essa conexão:

Use a IA para identificar Entidades Relacionadas.

Se o texto diz "AngioTC" logo após "TEP", a IA entende que aquele bloco é um suporte ao diagnóstico anterior, criando um vínculo de dependência que o símbolo > sozinho não explicaria perfeitamente.

## 4. Sugestão de Arquitetura (LLM + Regex Híbrido)
Não descarte totalmente os símbolos, use-os como "âncoras", mas valide com a IA.