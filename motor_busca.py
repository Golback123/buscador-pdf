import os
import re
import shutil
import unicodedata
from pypdf import PdfReader

CONECTORES = {"da", "de", "do", "dos", "das", "e"}


def normalizar(texto: str) -> str:
    """Remove acentos, padroniza espaços/quebras de linha e converte para minúsculas."""
    sem_acento = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return " ".join(sem_acento.split()).lower()


def contem_palavra(texto_limpo: str, palavra: str) -> bool:
    """Verifica se a palavra inteira aparece no texto."""
    return re.search(rf"\b{re.escape(palavra)}\b", texto_limpo) is not None


def gerar_filtros_de_nome(nome_digitado: str, extras_texto: str = ""):
    """
    Gera termos fortes e combinações parciais a partir de um ou mais nomes
    separados por vírgula ou quebra de linha, além de termos extras opcionais.
    """
    termos_fortes = set()
    pares_parciais = set()

    nomes_brutos = re.split(r"[,\n;]+", nome_digitado or "")
    for nome in nomes_brutos:
        nome_limpo = normalizar(nome)
        if not nome_limpo:
            continue

        termos_fortes.add(nome_limpo)
        partes = [p for p in nome_limpo.split() if p not in CONECTORES]

        if len(partes) >= 2:
            pares_parciais.add((partes[0], partes[-1]))
            termos_fortes.add(f"{partes[0]} {partes[-1]}")
        if len(partes) >= 3:
            pares_parciais.add((partes[0], partes[1]))
            pares_parciais.add((partes[1], partes[-1]))

    for extra in re.split(r"[,\n;]+", extras_texto or ""):
        extra_limpo = normalizar(extra)
        if not extra_limpo:
            continue
        if "+" in extra_limpo:
            a, b = [p.strip() for p in extra_limpo.split("+", 1)]
            if a and b:
                pares_parciais.add((a, b))
        else:
            termos_fortes.add(extra_limpo)

    return sorted(termos_fortes), sorted(pares_parciais)


def listar_pdfs(pasta: str) -> list[str]:
    """Percorre a pasta e todas as subpastas retornando os caminhos dos PDFs."""
    caminhos = []
    for pasta_atual, _, ficheiros in os.walk(pasta):
        for nome in sorted(ficheiros):
            if nome.lower().endswith(".pdf"):
                caminhos.append(os.path.join(pasta_atual, nome))
    return caminhos


def classificar_pdf(
    caminho: str,
    termos_fortes_norm: list[str],
    pares_norm: list[tuple[str, str]],
) -> str | None:
    """
    Retorna:
      - 'Forte' se encontrar nome completo ou termo forte
      - 'Parcial' se encontrar combinação de palavras na mesma página
      - None se não encontrar nada
    """
    achou_parcial = False
    try:
        leitor = PdfReader(caminho)
        for pagina in leitor.pages:
            texto_limpo = normalizar(pagina.extract_text() or "")
            if not texto_limpo:
                continue

            if any(termo in texto_limpo for termo in termos_fortes_norm):
                return "Forte"

            if not achou_parcial and any(
                contem_palavra(texto_limpo, p1) and contem_palavra(texto_limpo, p2)
                for p1, p2 in pares_norm
            ):
                achou_parcial = True
    except Exception:
        return None

    return "Parcial" if achou_parcial else None


def copiar_pdf(caminho_origem: str, pasta_base: str, pasta_destino: str) -> str:
    """Copia o PDF para a pasta de destino evitando conflito de nomes entre subpastas."""
    relativo = os.path.relpath(caminho_origem, pasta_base)
    nome_arquivo = relativo.replace(os.sep, " - ")
    destino_final = os.path.join(pasta_destino, nome_arquivo)
    shutil.copy2(caminho_origem, destino_final)
    return destino_final