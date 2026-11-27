import gc
import os
import re
import shutil
import unicodedata
from pypdf import PdfReader

CONECTORES = {"da", "de", "do", "dos", "das", "e"}


def normalizar(texto: str) -> str:
    """Junta hífens de quebra de linha, remove acentos, padroniza espaços e passa para minúsculas."""
    texto_sem_hifen = re.sub(r"(\w+)-\s*\n\s*(\w+)", r"\1\2", texto)
    sem_acento = unicodedata.normalize("NFKD", texto_sem_hifen)
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return " ".join(sem_acento.split()).lower()


def contem_palavra(texto_limpo: str, palavra: str) -> bool:
    """Verifica se a palavra inteira aparece no texto."""
    return re.search(rf"\b{re.escape(palavra)}\b", texto_limpo) is not None


def _extrair_trecho(texto_limpo: str, anchor: str, raio: int = 45) -> str:
    """Retorna um trecho curto em volta do termo encontrado para facilitar a conferência."""
    idx = texto_limpo.find(anchor)
    if idx == -1:
        return ""
    inicio = max(0, idx - raio)
    fim = min(len(texto_limpo), idx + len(anchor) + raio)
    trecho = texto_limpo[inicio:fim].strip()
    prefixo = "..." if inicio > 0 else ""
    sufixo = "..." if fim < len(texto_limpo) else ""
    return f"{prefixo}{trecho}{sufixo}"


def gerar_filtros_de_nome(nome_digitado: str, extras_texto: str = ""):
    """
    Gera termos fortes e combinações parciais a partir de um ou mais nomes
    separados por vírgula, ponto e vírgula ou quebra de linha, além de termos extras.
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


def analisar_pdf(
    caminho: str,
    termos_fortes_norm: list[str],
    pares_norm: list[tuple[str, str]],
) -> dict:
    """
    Analisa o PDF página por página e retorna um dicionário com:
      - status: 'Forte', 'Parcial', 'SemTexto', 'ErroLeitura' ou 'Nao'
      - paginas: lista de números de página (1-based) onde houve match
      - trecho: exemplo curto do contexto encontrado
    """
    paginas_forte = []
    paginas_parcial = []
    trecho_forte = ""
    trecho_parcial = ""
    teve_texto = False
    leitor = None

    try:
        leitor = PdfReader(caminho)
        for num_pag, pagina in enumerate(leitor.pages, start=1):
            texto_bruto = pagina.extract_text() or ""
            texto_limpo = normalizar(texto_bruto)
            if not texto_limpo:
                continue

            teve_texto = True

            termo_achado = next((t for t in termos_fortes_norm if t in texto_limpo), None)
            if termo_achado:
                paginas_forte.append(num_pag)
                if not trecho_forte:
                    trecho_forte = _extrair_trecho(texto_limpo, termo_achado)
                continue

            par_achado = next(
                ((p1, p2) for p1, p2 in pares_norm if contem_palavra(texto_limpo, p1) and contem_palavra(texto_limpo, p2)),
                None,
            )
            if par_achado:
                paginas_parcial.append(num_pag)
                if not trecho_parcial:
                    trecho_parcial = _extrair_trecho(texto_limpo, par_achado[0])
    except Exception:
        return {"status": "ErroLeitura", "paginas": [], "trecho": ""}
    finally:
        leitor = None
        gc.collect()

    if paginas_forte:
        return {"status": "Forte", "paginas": paginas_forte, "trecho": trecho_forte}
    if paginas_parcial:
        return {"status": "Parcial", "paginas": paginas_parcial, "trecho": trecho_parcial}
    if not teve_texto:
        return {"status": "SemTexto", "paginas": [], "trecho": ""}
    return {"status": "Nao", "paginas": [], "trecho": ""}


def classificar_pdf(
    caminho: str,
    termos_fortes_norm: list[str],
    pares_norm: list[tuple[str, str]],
) -> str:
    """Mantém compatibilidade devolvendo apenas o status em string."""
    return analisar_pdf(caminho, termos_fortes_norm, pares_norm)["status"]


def copiar_pdf(
    caminho_origem: str,
    pasta_base: str,
    pasta_destino: str,
    indice: int | None = None,
) -> str:
    """Copia o PDF para a pasta de destino com prefixo único para evitar sobrescrita."""
    relativo = os.path.relpath(caminho_origem, pasta_base)
    nome_seguro = relativo.replace(os.sep, " - ")
    if indice is not None:
        nome_arquivo = f"{indice:03d}_{nome_seguro}"
    else:
        nome_arquivo = nome_seguro
    destino_final = os.path.join(pasta_destino, nome_arquivo)
    shutil.copy2(caminho_origem, destino_final)
    return destino_final