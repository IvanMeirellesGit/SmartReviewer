# Smart Reviewer

Sistema de ranqueamento e triagem inteligente para revisões sistemáticas de literatura.

## Como rodar

### Usando o venv existente (se já tiver o projeto na máquina)

```bash
source venv/bin/activate
uvicorn main:app --reload --host 0.0.0.0 --port 5000
```

### Alternativa (se o comando uvicorn falhar)

```bash
./venv/bin/python -m uvicorn main:app --reload --host 0.0.0.0 --port 5000
```

## Se você acabou de clonar o repositório

1. Crie e ative o ambiente virtual
```bash
python3 -m venv venv
source venv/bin/activate
```

2. Instale as dependências
```bash
pip install -r requirements.txt
```

3. Rode o servidor
```bash
uvicorn main:app --reload --host 0.0.0.0 --port 5000
```

4. Abra no navegador
- Site: http://localhost:5000
- API Docs: http://localhost:5000/docs

## Dependências principais

- FastAPI
- Uvicorn
- Pandas
- NumPy
- OpenPyXL
- httpx
- python-multipart
- aiofiles

## Pré-requisitos

- Python 3.10+
- pip
- Conexão com internet (frontend usa Tailwind via CDN)
- Ollama (opcional) apenas se quiser usar triagem com IA local

## Observações

- O diretório `sessions/` é ignorado pelo git.
- Para parar o servidor: Ctrl+C
