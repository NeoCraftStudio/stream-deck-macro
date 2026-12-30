"""Exercises the missing-sound-file detection, with no GUI and no audio.

Why this exists: a folder on D: was renamed and all ten configured sounds
went silent at once. Nothing was logged and nothing was shown, so the symptom
("pressing a key does nothing") was indistinguishable from a dead pad, a dead
USB cable or a broken mixer. v4.7.0 checks the paths; this checks the check.

Like test_mic_mixer.py, it lifts the real functions straight out of app.py and
runs them against stubs, so it tests the SHIPPING code rather than a copy. It
fails loudly if the marker lines move instead of silently passing.

Run:  .venv\\Scripts\\python.exe tests\\test_sound_paths.py
"""
import io
import os
import sys
import tempfile

INICIO = "# Paths already reported this run."
FIM = "def fill_missing_defaults("

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(RAIZ, "app.py")

falhas = []
avisos = []       # o que notify_tray recebeu
registros = []    # o que log() recebeu


def carregar(config):
    texto = io.open(APP, encoding="utf-8").read()
    if INICIO not in texto or FIM not in texto:
        raise SystemExit(
            "FALHA: nao achei a secao da checagem de sons em app.py. Se ela "
            "foi movida, atualize INICIO/FIM neste arquivo."
        )
    corpo = texto[texto.index(INICIO):texto.index(FIM)]
    ns = {
        "os": os,
        "config": config,
        "log": lambda m: registros.append(m),
        "notify_tray": lambda m, icon=None: avisos.append(m),
        "tr": lambda chave, **kw: f"{chave}:{kw}",
    }
    exec(compile(corpo, "app.py[sons]", "exec"), ns)
    return ns


def checa(nome, condicao, detalhe=""):
    if condicao:
        print(f"  ok    {nome}")
    else:
        print(f"  FALHA {nome}  {detalhe}")
        falhas.append(nome)


def botoes(*acoes):
    """{'0': {'layer1': acao}, ...} a partir de uma lista de acoes."""
    return {"buttons": {str(i): {"layer1": a} for i, a in enumerate(acoes)}}


def som(caminho):
    return {"type": "sound", "value": caminho}


def main():
    with tempfile.TemporaryDirectory() as tmp:
        existe = os.path.join(tmp, "existe.wav")
        io.open(existe, "wb").write(b"\x00" * 16)
        sumiu = os.path.join(tmp, "nao-existe.wav")

        print("coleta das acoes de som")
        ns = carregar(botoes(
            som(existe),
            som(sumiu),
            {"type": "keyboard", "value": "ctrl+c"},
            {"type": "empty"},
        ))
        achadas = ns["configured_sounds"]()
        checa("so as acoes de som entram", len(achadas) == 2,
              f"achou {len(achadas)}")
        checa("devolve (botao, camada, caminho)",
              all(len(t) == 3 for t in achadas))
        checa("a camada vem junto",
              all(t[1] == "layer1" for t in achadas))

        print()
        print("deteccao do que sumiu")
        registros.clear(); avisos.clear()
        faltando = ns["check_sound_files"]()
        checa("so o ausente e apontado",
              [t[2] for t in faltando] == [sumiu],
              str(faltando))
        checa("o caminho vai para o log",
              any(sumiu in r for r in registros), str(registros))
        checa("o botao vai para o log",
              any("botão 1" in r for r in registros), str(registros))
        checa("um aviso, nao um por arquivo", len(avisos) == 1, str(avisos))
        checa("o aviso diz quantos", "'n': 1" in avisos[0], str(avisos))

        print()
        print("nada ausente, nada dito")
        registros.clear(); avisos.clear()
        ns = carregar(botoes(som(existe), som(existe)))
        checa("lista vazia", ns["check_sound_files"]() == [])
        checa("nenhum aviso", avisos == [], str(avisos))
        checa("nenhum registro", registros == [], str(registros))

        print()
        print("casos de borda")
        registros.clear(); avisos.clear()
        ns = carregar(botoes(som("")))
        checa("caminho vazio conta como ausente",
              len(ns["check_sound_files"]()) == 1)

        ns = carregar({"buttons": {}})
        checa("config sem botoes nao explode", ns["check_sound_files"]() == [])

        ns = carregar({})
        checa("config sem a chave buttons nao explode",
              ns["check_sound_files"]() == [])

        ns = carregar({"buttons": {"0": "lixo", "1": None}})
        checa("botao que nao e dicionario e ignorado",
              ns["check_sound_files"]() == [])

        ns = carregar({"buttons": {"0": {"layer1": "lixo", "layer2": None}}})
        checa("camada que nao e dicionario e ignorada",
              ns["check_sound_files"]() == [])

        registros.clear(); avisos.clear()
        ns = carregar(botoes(som(sumiu), som(sumiu + "2"), som(sumiu + "3")))
        faltando = ns["check_sound_files"]()
        checa("tres ausentes, tres linhas de log",
              len(faltando) == 3 and len(registros) == 3, str(registros))
        checa("tres ausentes, ainda um aviso so", len(avisos) == 1)
        checa("o aviso soma os tres", "'n': 3" in avisos[0], str(avisos))

        print()
        print("memoria de avisos ja dados")
        checa("_sound_warned comeca vazio",
              isinstance(ns["_sound_warned"], set) and not ns["_sound_warned"])

    print()
    if falhas:
        print(f"{len(falhas)} falha(s): " + ", ".join(falhas))
        sys.exit(1)
    print("todos os testes passaram")


if __name__ == "__main__":
    main()
