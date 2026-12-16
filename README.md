# tea-rotina-backend

## Testes automatizados

Os testes usam um banco PostgreSQL separado (`tea_rotina_test`, ou o valor de
`TEST_DB_NAME`, que precisa terminar com `_test`). Ele é criado e recriado
automaticamente no servidor do `.env`; o banco de desenvolvimento não é tocado.

```bash
pip install -r requirements-dev.txt
python -m pytest
```
