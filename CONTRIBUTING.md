# Contribuição e fluxo Git

## Antes do primeiro commit

1. Copie `.env.example` para `.env` apenas localmente.
2. Confirme que `git status --short` não mostra `.env`, banco, snapshots, logs, HARs ou imagens de diagnóstico.
3. Revise as configurações Nginx e remova valores específicos de ambiente caso o repositório seja compartilhado.
4. Execute a validação sintática descrita abaixo.
5. Revise `git diff --cached` depois de selecionar os arquivos.

## Organização de alterações

- Mantenha cada commit coeso. Atualizações de dependências podem acompanhar uma correção de segurança quando forem parte da mesma revisão e estiverem documentadas.
- Preserve a distinção entre `proxy.py` (principal), `templates/` (frontend Flask) e `frontend/`/`python/` (legado ou implantação estática).
- Não use `init_db.py` como ferramenta de migração.
- Ao alterar uma rota ou variável de ambiente, atualize `docs/API.md` ou `docs/SETUP.md`.

## Validações sem iniciar o equipamento

```powershell
python -c "import ast, pathlib; [ast.parse(p.read_text(encoding='utf-8'), filename=str(p)) for p in pathlib.Path('.').rglob('*.py')]; print('Python syntax OK')"
git check-ignore -v .env instance/portaria.db snapshots/example.jpg python/device_api.log capture.har
```

A validação acima não conecta ao DVR, não executa Selenium e não inicia threads do Flask.

## Commit e envio

Use commits pequenos e descritivos. O projeto já possui `origin`; confirme branch, staging e destino antes de qualquer push. Como o código integra um dispositivo físico, o envio deve ocorrer somente após o checklist de `SECURITY.md` e revisão do histórico.
