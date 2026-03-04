🚀 SoftFactory Monitor

Sistema web para gerenciamento ágil de times de desenvolvimento, com Kanban, Sprints, Dashboard, Equipe e Simulação de CI/CD, utilizando Python puro + SQLite, sem dependências externas.

Desenvolvido por Eduardo Felype.

📌 Sobre o Projeto

O SoftFactory Monitor é uma aplicação web leve que simula o ambiente de uma software house, permitindo:

📋 Gestão de tarefas (Kanban)

🏃 Controle de Sprints

📊 Dashboard com métricas

👥 Gestão de equipe

🔁 Simulação de Pipeline CI/CD

📉 Burndown Chart da sprint ativa

📊 Distribuição de tarefas por desenvolvedor

Tudo rodando apenas com:

Python 3

SQLite

HTTP Server nativo do Python

Sem frameworks. Sem bibliotecas externas. Zero dependências.

🛠️ Tecnologias Utilizadas

Python 3

SQLite

HTML5 + CSS3

JavaScript Vanilla

Chart.js (CDN)

▶️ Como Executar
1️⃣ Clone o repositório
git clone https://github.com/seu-usuario/softfactory-monitor.git
cd softfactory-monitor
2️⃣ Execute o projeto
python3 softfactory.py
3️⃣ Acesse no navegador
http://localhost:8000

O banco softfactory.db será criado automaticamente na primeira execução.

📂 Estrutura do Projeto
softfactory-monitor/
│
├── softfactory.py   # Servidor HTTP + API + Banco SQLite
├── softfactory.db   # Banco de dados (gerado automaticamente)
└── README.md
🧠 Funcionalidades
📊 Dashboard

Cards com status das tarefas

Sprint ativa com progresso

Burndown Chart automático

Últimos pipelines executados

Gráfico de tarefas por desenvolvedor

🗂️ Kanban Board

Colunas: A Fazer | Em Andamento | Concluído

Movimentação de tarefas

Story Points

Prioridades

Tags

Filtro por Sprint

🏃 Sprints

Criação de sprints

Definição de objetivo

Período de início/fim

Status (Planejada, Ativa, Concluída)

Métricas automáticas por sprint

👥 Equipe

Cadastro de desenvolvedores

Função/Cargo

Status (Online, Ocupado, Offline)

Distribuição de tarefas por membro

🔁 CI/CD Pipeline (Simulado)

Disparo manual de pipeline

Branch

Commit

Autor

Status por estágio

Histórico de execuções

🎯 Objetivo do Projeto

Este projeto foi desenvolvido para:

Demonstrar domínio de backend com Python puro

Trabalhar com SQLite e modelagem relacional

Simular ambiente real de Engenharia de Software

Aplicar conceitos de:

Scrum

Kanban

CI/CD

Métricas ágeis

Organização de times

🔐 Banco de Dados

O sistema cria automaticamente as seguintes tabelas:

members

tasks

sprints

pipelines

Utiliza:

Foreign Keys

WAL mode

Context manager para controle de transações

💡 Diferencial

✔ Zero dependências externas
✔ Backend e frontend no mesmo arquivo
✔ Banco local automático
✔ Arquitetura limpa e organizada
✔ Ideal para estudo de Engenharia de Software

📈 Possíveis Melhorias Futuras

Autenticação de usuários

Permissões por perfil

Integração real com GitHub Actions

Exportação de relatórios

Deploy em VPS

Containerização com Docker

👨‍💻 Autor

Eduardo Felype Liberal Santos
Estudante de Engenharia de Software
Estagiário de Engenharia de Software

📌 Focado em:

Automação

Engenharia de Software

DevOps

Dados

Backend
