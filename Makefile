.PHONY: install run test lint format docker demo

install:      ## Instala dependências de desenvolvimento
	pip install -r requirements-dev.txt

run:          ## Sobe a API com recarregamento automático
	uvicorn app.main:app --reload

test:         ## Roda os testes com cobertura
	pytest --cov --cov-report=term-missing

lint:         ## Verifica estilo e erros comuns
	ruff check .
	ruff format --check .

format:       ## Formata o código
	ruff check --fix .
	ruff format .

docker:       ## Sobe com Docker Compose
	docker compose up --build

demo:         ## Roda a análise de exemplo no terminal
	python -m app.cli examples/curriculo_exemplo.txt examples/vaga_estagio_backend.txt
