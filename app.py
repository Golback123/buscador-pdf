import gc
import os
import shutil
import tempfile
import zipfile
import streamlit as st
from motor_busca import analisar_pdf, gerar_filtros_de_nome

st.set_page_config(page_title="Buscador de Nomes em PDFs", layout="centered")
st.title("Buscador de Nomes em PDFs")
st.write("Digite o nome de quem você quer procurar, envie os PDFs e baixe o resumo ou os arquivos encontrados.")

if "uploader_key" not in st.session_state:
    st.session_state.uploader_key = 0
if "resultado_busca" not in st.session_state:
    st.session_state.resultado_busca = None


def limpar_tudo():
    st.session_state.uploader_key += 1
    st.session_state.resultado_busca = None


def _coletar_arquivos_para_analise(arquivos_enviados, pasta_trabalho: str) -> list[tuple[str, str]]:
    """
    Salva PDFs enviados e extrai PDFs de arquivos .zip dentro da pasta temporária.
    Retorna uma lista de (rotulo_exibicao, caminho_local).
    """
    itens = []
    pasta_extracao = os.path.join(pasta_trabalho, "_extraidos")
    os.makedirs(pasta_extracao, exist_ok=True)
    contador = 0

    for up_file in arquivos_enviados:
        nome_base = os.path.basename(up_file.name)
        ext = os.path.splitext(nome_base)[1].lower()

        if ext == ".pdf":
            contador += 1
            caminho_local = os.path.join(pasta_trabalho, f"{contador:04d}_{nome_base}")
            with open(caminho_local, "wb") as f:
                f.write(up_file.getbuffer())
            itens.append((nome_base, caminho_local))

        elif ext == ".zip":
            caminho_zip = os.path.join(pasta_trabalho, f"pacote_{contador:04d}.zip")
            with open(caminho_zip, "wb") as f:
                f.write(up_file.getbuffer())

            try:
                with zipfile.ZipFile(caminho_zip, "r") as zf:
                    for membro in sorted(zf.namelist()):
                        if membro.endswith("/") or not membro.lower().endswith(".pdf"):
                            continue
                        membro_limpo = os.path.normpath(membro).lstrip("\\/")
                        if membro_limpo.startswith("..") or "__MACOSX" in membro_limpo:
                            continue

                        contador += 1
                        destino_extraido = os.path.join(
                            pasta_extracao, f"{contador:04d}_{os.path.basename(membro_limpo)}"
                        )
                        with zf.open(membro) as fonte, open(destino_extraido, "wb") as alvo:
                            shutil.copyfileobj(fonte, alvo)

                        rotulo_zip = f"{membro_limpo} (em {nome_base})"
                        itens.append((rotulo_zip, destino_extraido))
            finally:
                try:
                    os.remove(caminho_zip)
                except OSError:
                    pass

    return itens


nome_alvo = st.text_input(
    "Nome(s) para buscar (separe por vírgula se quiser mais de um)",
    placeholder="Ex.: Ana Maria Silva, Joao Pedro Souza",
)

extras = st.text_input(
    "Variações ou pares extras opcionais (opcional)",
    placeholder="Ex.: ana maria, joao + souza",
)

apenas_sim = st.checkbox("Mostrar apenas arquivos com ocorrência (Sim)", value=True)
mostrar_sem_texto = st.checkbox("Avisar PDFs sem texto selecionável (imagem/scan)", value=True)
incluir_trecho = st.checkbox("Incluir trecho curto da página no resumo", value=True)

st.info(
    "**Como enviar os arquivos:**\n"
    "- Apenas arquivos **`.pdf`** ou **`.zip`** (com PDFs dentro) são aceitos.\n"
    "- Se você arrastar uma pasta com arquivos **`.doc` / `.docx`**, o navegador vai marcá-los em vermelho como não permitidos — basta clicar no **`x`** deles ou enviar apenas os `.pdf`.\n"
    "- Em lotes muito grandes, envie por partes (ex.: mês a mês) para evitar limite de memória."
)

arquivos_enviados = st.file_uploader(
    "Selecione os arquivos PDF ou um arquivo .zip com PDFs",
    type=["pdf", "zip"],
    accept_multiple_files=True,
    key=f"pdf_uploader_{st.session_state.uploader_key}",
)

if arquivos_enviados and len(arquivos_enviados) > 80:
    st.warning("Você selecionou muitos arquivos de uma vez. Se a página reiniciar por memória, envie em lotes menores.")

col_buscar, col_limpar = st.columns([2, 1])

with col_buscar:
    iniciar_busca = st.button("Buscar nos PDFs", type="primary", use_container_width=True)

with col_limpar:
    st.button(
        "Limpar PDFs",
        on_click=limpar_tudo,
        disabled=not arquivos_enviados and st.session_state.resultado_busca is None,
        use_container_width=True,
    )

if iniciar_busca:
    if not nome_alvo.strip() and not extras.strip():
        st.warning("Digite pelo menos um nome ou termo de busca.")
    elif not arquivos_enviados:
        st.warning("Envie pelo menos um arquivo PDF ou .zip.")
    else:
        termos_fortes, pares_parciais = gerar_filtros_de_nome(nome_alvo, extras)

        barra = st.progress(0)
        status = st.empty()

        termo_titulo = nome_alvo.strip() or extras.strip()
        linhas_resumo = [
            f"RESUMO DE OCORRÊNCIAS - {termo_titulo}",
            "=" * 55,
        ]
        ocorrencias_ui = []
        outros_ui = []

        total_sim = 0
        total_forte = 0
        total_parcial = 0
        total_sem_texto = 0
        total_erro = 0
        zip_bytes = None

        with tempfile.TemporaryDirectory() as tmpdir:
            pasta_achados = os.path.join(tmpdir, "encontrados")
            os.makedirs(pasta_achados, exist_ok=True)

            itens_pdf = _coletar_arquivos_para_analise(arquivos_enviados, tmpdir)
            total = len(itens_pdf)

            if total == 0:
                st.warning("Nenhum arquivo .pdf foi encontrado nos envios.")
            else:
                if total > 80:
                    st.info(f"Total de {total} PDFs prontos para análise. Caso haja limite de memória, divida em lotes menores.")

                for i, (rotulo_arquivo, caminho_pdf) in enumerate(itens_pdf, start=1):
                    status.text(f"Analisando {i}/{total}: {rotulo_arquivo}")
                    nome_base = os.path.basename(caminho_pdf)
                    nome_limpo_zip = nome_base.split("_", 1)[1] if "_" in nome_base else nome_base

                    info = analisar_pdf(caminho_pdf, termos_fortes, pares_parciais)
                    status_pdf = info["status"]
                    pags_str = ", ".join(str(p) for p in info["paginas"])

                    if status_pdf in ("Forte", "Parcial"):
                        total_sim += 1
                        nome_zip = f"{i:03d}_{nome_limpo_zip}"
                        shutil.copy2(caminho_pdf, os.path.join(pasta_achados, nome_zip))

                        if status_pdf == "Forte":
                            total_forte += 1
                            rotulo_status = f"Sim (Forte - pág. {pags_str})"
                        else:
                            total_parcial += 1
                            rotulo_status = f"Sim (Parcial - conferir - pág. {pags_str})"

                        linhas_resumo.append(f"{i}° - {rotulo_status} -> {rotulo_arquivo}")
                        if incluir_trecho and info["trecho"]:
                            linhas_resumo.append(f"    Trecho: {info['trecho']}")

                        ocorrencias_ui.append({
                            "indice": i,
                            "tipo": status_pdf,
                            "arquivo": rotulo_arquivo,
                            "paginas": pags_str,
                            "trecho": info["trecho"] if incluir_trecho else "",
                        })
                    elif status_pdf == "SemTexto":
                        total_sem_texto += 1
                        if mostrar_sem_texto:
                            linhas_resumo.append(f"{i}° - Sem texto (imagem/scan) -> {rotulo_arquivo}")
                            outros_ui.append(f"#{i} · **Sem texto (imagem/scan)** — {rotulo_arquivo}")
                    elif status_pdf == "ErroLeitura":
                        total_erro += 1
                        if mostrar_sem_texto:
                            linhas_resumo.append(f"{i}° - Erro ao ler PDF -> {rotulo_arquivo}")
                            outros_ui.append(f"#{i} · **Erro ao ler PDF** — {rotulo_arquivo}")
                    elif not apenas_sim:
                        linhas_resumo.append(f"{i}° - Não -> {rotulo_arquivo}")
                        outros_ui.append(f"#{i} · Não encontrado — {rotulo_arquivo}")

                    try:
                        os.remove(caminho_pdf)
                    except OSError:
                        pass

                    if i % 15 == 0:
                        gc.collect()

                    barra.progress(i / total)

                linhas_resumo.extend([
                    "",
                    "=" * 55,
                    f"Total analisado: {total}",
                    f"Total com ocorrência (Sim): {total_sim}",
                    f"  - Correspondência forte: {total_forte}",
                    f"  - Correspondência parcial (conferir): {total_parcial}",
                    f"PDFs sem texto selecionável: {total_sem_texto}",
                    f"PDFs com erro de leitura: {total_erro}",
                ])
                relatorio_str = "\n".join(linhas_resumo)

                if total_sim > 0:
                    zip_path = os.path.join(tmpdir, "pdfs_encontrados.zip")
                    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                        for nome in sorted(os.listdir(pasta_achados)):
                            zf.write(os.path.join(pasta_achados, nome), arcname=nome)
                    with open(zip_path, "rb") as zf:
                        zip_bytes = zf.read()

                st.session_state.resultado_busca = {
                    "termo_titulo": termo_titulo,
                    "total": total,
                    "total_sim": total_sim,
                    "total_forte": total_forte,
                    "total_parcial": total_parcial,
                    "total_sem_texto": total_sem_texto,
                    "total_erro": total_erro,
                    "ocorrencias_ui": ocorrencias_ui,
                    "outros_ui": outros_ui,
                    "relatorio": relatorio_str,
                    "zip_bytes": zip_bytes,
                    "termos_fortes": termos_fortes,
                    "pares_parciais": pares_parciais,
                }

        barra.empty()
        status.empty()
        gc.collect()

res = st.session_state.resultado_busca
if res is not None:
    st.divider()
    st.subheader(f"Resultados para: {res['termo_titulo']}")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Analisados", res["total"])
    m2.metric("Encontrados", res["total_sim"])
    m3.metric("Fortes", res["total_forte"])
    m4.metric("Parciais", res["total_parcial"])

    if res["total_sem_texto"] > 0:
        st.info(f"{res['total_sem_texto']} PDF(s) não possuíam texto selecionável (podem ser imagens digitalizadas).")

    if res["ocorrencias_ui"]:
        st.markdown("### Arquivos com ocorrência")
        for item in res["ocorrencias_ui"]:
            with st.container(border=True):
                topo_esq, topo_dir = st.columns([3, 1])
                with topo_esq:
                    st.markdown(f"**#{item['indice']} · `{item['arquivo']}`**")
                with topo_dir:
                    if item["tipo"] == "Forte":
                        st.markdown("🟢 **Forte**")
                    else:
                        st.markdown("🟡 **Parcial (conferir)**")

                st.caption(f"Páginas: **{item['paginas']}**")
                if item["trecho"]:
                    st.markdown(f"> {item['trecho']}")
    else:
        st.warning("Nenhuma ocorrência encontrada nos arquivos analisados.")

    if res["outros_ui"]:
        with st.expander(f"Outros arquivos listados ({len(res['outros_ui'])})"):
            for linha in res["outros_ui"]:
                st.markdown(f"- {linha}")

    with st.expander("Ver filtros gerados automaticamente"):
        st.write("**Termos fortes:**", res["termos_fortes"])
        st.write("**Combinações na mesma página:**", res["pares_parciais"])

    st.markdown("### Exportar")
    c_txt, c_zip = st.columns(2)
    with c_txt:
        st.download_button(
            "Baixar resumo (.txt)",
            data=res["relatorio"].encode("utf-8"),
            file_name="resumo_limpo.txt",
            mime="text/plain",
            use_container_width=True,
        )
    with c_zip:
        if res["zip_bytes"] is not None:
            st.download_button(
                "Baixar PDFs encontrados (.zip)",
                data=res["zip_bytes"],
                file_name="pdfs_encontrados.zip",
                mime="application/zip",
                use_container_width=True,
            )