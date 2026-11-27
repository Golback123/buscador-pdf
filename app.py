import gc
import os
import shutil
import tempfile
import zipfile
import streamlit as st
from motor_busca import classificar_pdf, gerar_filtros_de_nome

st.set_page_config(page_title="Buscador de Nomes em PDFs", layout="centered")
st.title("Buscador de Nomes em PDFs")
st.write("Digite o nome de quem você quer procurar, envie os PDFs e baixe o resumo ou os arquivos encontrados.")
st.caption("Dica: em lotes grandes, envie por partes (ex.: por mês) para evitar excesso de memória. Resultados parciais exigem conferência visual no PDF.")

if "uploader_key" not in st.session_state:
    st.session_state.uploader_key = 0
if "resultado_busca" not in st.session_state:
    st.session_state.resultado_busca = None


def limpar_tudo():
    st.session_state.uploader_key += 1
    st.session_state.resultado_busca = None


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

arquivos_enviados = st.file_uploader(
    "Selecione os arquivos PDF",
    type=["pdf"],
    accept_multiple_files=True,
    key=f"pdf_uploader_{st.session_state.uploader_key}",
)

if arquivos_enviados and len(arquivos_enviados) > 80:
    st.warning("Você selecionou muitos PDFs de uma vez. Se a página reiniciar por memória, envie em lotes menores.")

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
        st.warning("Envie pelo menos um arquivo PDF.")
    else:
        termos_fortes, pares_parciais = gerar_filtros_de_nome(nome_alvo, extras)

        barra = st.progress(0)
        status = st.empty()

        linhas_resumo = [
            f"RESUMO DE OCORRÊNCIAS - {nome_alvo.strip() or extras.strip()}",
            "=" * 50,
        ]
        total_sim = 0
        total_forte = 0
        total_parcial = 0
        total_sem_texto = 0
        total_erro = 0
        zip_bytes = None

        with tempfile.TemporaryDirectory() as tmpdir:
            pasta_achados = os.path.join(tmpdir, "encontrados")
            os.makedirs(pasta_achados, exist_ok=True)

            total = len(arquivos_enviados)
            for i, up_file in enumerate(arquivos_enviados, start=1):
                status.text(f"Analisando {i}/{total}: {up_file.name}")
                nome_base = os.path.basename(up_file.name)
                caminho_pdf = os.path.join(tmpdir, f"{i:04d}_{nome_base}")

                with open(caminho_pdf, "wb") as f:
                    f.write(up_file.getbuffer())

                status_pdf = classificar_pdf(caminho_pdf, termos_fortes, pares_parciais)

                if status_pdf in ("Forte", "Parcial"):
                    total_sim += 1
                    nome_zip = f"{i:03d}_{nome_base}"
                    shutil.copy2(caminho_pdf, os.path.join(pasta_achados, nome_zip))
                    if status_pdf == "Forte":
                        total_forte += 1
                        rotulo = "Sim (Forte)"
                    else:
                        total_parcial += 1
                        rotulo = "Sim (Parcial - conferir)"
                    linhas_resumo.append(f"{i}° - {rotulo} -> {nome_base}")
                elif status_pdf == "SemTexto":
                    total_sem_texto += 1
                    if mostrar_sem_texto:
                        linhas_resumo.append(f"{i}° - Sem texto (imagem/scan) -> {nome_base}")
                elif status_pdf == "ErroLeitura":
                    total_erro += 1
                    if mostrar_sem_texto:
                        linhas_resumo.append(f"{i}° - Erro ao ler PDF -> {nome_base}")
                elif not apenas_sim:
                    linhas_resumo.append(f"{i}° - Não -> {nome_base}")

                # Remove o arquivo temporário logo após ler para poupar disco/memória
                try:
                    os.remove(caminho_pdf)
                except OSError:
                    pass

                if i % 15 == 0:
                    gc.collect()

                barra.progress(i / total)

            linhas_resumo.extend([
                "",
                "=" * 50,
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

        barra.empty()
        status.empty()
        gc.collect()

        st.session_state.resultado_busca = {
            "total": total,
            "total_sim": total_sim,
            "total_sem_texto": total_sem_texto,
            "relatorio": relatorio_str,
            "zip_bytes": zip_bytes,
            "termos_fortes": termos_fortes,
            "pares_parciais": pares_parciais,
        }

res = st.session_state.resultado_busca
if res is not None:
    with st.expander("Ver filtros gerados automaticamente"):
        st.write("**Termos fortes:**", res["termos_fortes"])
        st.write("**Combinações na mesma página:**", res["pares_parciais"])

    st.success(f"Concluído! {res['total_sim']} ocorrência(s) em {res['total']} arquivo(s).")
    if res["total_sem_texto"] > 0:
        st.info(f"{res['total_sem_texto']} PDF(s) não possuíam texto selecionável (podem ser imagens digitalizadas).")

    st.text_area("Resultado", res["relatorio"], height=260)

    st.download_button(
        "Baixar resumo (.txt)",
        data=res["relatorio"].encode("utf-8"),
        file_name="resumo_limpo.txt",
        mime="text/plain",
    )

    if res["zip_bytes"] is not None:
        st.download_button(
            "Baixar PDFs encontrados (.zip)",
            data=res["zip_bytes"],
            file_name="pdfs_encontrados.zip",
            mime="application/zip",
        )