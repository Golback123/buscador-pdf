import os
import shutil
import tempfile
import zipfile
import streamlit as st
from motor_busca import classificar_pdf, gerar_filtros_de_nome

st.set_page_config(page_title="Buscador de Nomes em PDFs", layout="centered")
st.title("Buscador de Nomes em PDFs")
st.write("Digite o nome de quem você quer procurar, envie os PDFs e baixe o resumo ou os arquivos encontrados.")

nome_alvo = st.text_input(
    "Nome(s) para buscar (separe por vírgula se quiser mais de um)",
    placeholder="Ex.: Ana Maria Silva, Joao Pedro Souza",
)

extras = st.text_input(
    "Variações ou pares extras opcionais (opcional)",
    placeholder="Ex.: ana maria, joao + souza",
)

apenas_sim = st.checkbox("Mostrar apenas arquivos com ocorrência (Sim)", value=True)

arquivos_enviados = st.file_uploader(
    "Selecione os arquivos PDF",
    type=["pdf"],
    accept_multiple_files=True,
)

if st.button("Buscar nos PDFs", type="primary"):
    if not nome_alvo.strip() and not extras.strip():
        st.warning("Digite pelo menos um nome ou termo de busca.")
    elif not arquivos_enviados:
        st.warning("Envie pelo menos um arquivo PDF.")
    else:
        termos_fortes, pares_parciais = gerar_filtros_de_nome(nome_alvo, extras)

        with st.expander("Ver filtros gerados automaticamente"):
            st.write("**Termos fortes:**", termos_fortes)
            st.write("**Combinações na mesma página:**", pares_parciais)

        barra = st.progress(0)
        status = st.empty()

        linhas_resumo = [
            f"RESUMO DE OCORRÊNCIAS - {nome_alvo.strip() or extras.strip()}",
            "=" * 45,
        ]
        total_sim = 0
        total_forte = 0
        total_parcial = 0

        with tempfile.TemporaryDirectory() as tmpdir:
            pasta_achados = os.path.join(tmpdir, "encontrados")
            os.makedirs(pasta_achados, exist_ok=True)

            total = len(arquivos_enviados)
            for i, up_file in enumerate(arquivos_enviados, start=1):
                status.text(f"Analisando {i}/{total}: {up_file.name}")
                caminho_pdf = os.path.join(tmpdir, up_file.name)
                with open(caminho_pdf, "wb") as f:
                    f.write(up_file.getbuffer())

                tipo = classificar_pdf(caminho_pdf, termos_fortes, pares_parciais)
                if tipo is not None:
                    total_sim += 1
                    shutil.copy2(caminho_pdf, os.path.join(pasta_achados, up_file.name))
                    if tipo == "Forte":
                        total_forte += 1
                        rotulo = "Sim (Forte)"
                    else:
                        total_parcial += 1
                        rotulo = "Sim (Parcial)"
                    linhas_resumo.append(f"{i}° - {rotulo} -> {up_file.name}")
                elif not apenas_sim:
                    linhas_resumo.append(f"{i}° - Não -> {up_file.name}")

                barra.progress(i / total)

            linhas_resumo.extend([
                "",
                "=" * 45,
                f"Total analisado: {total}",
                f"Total com ocorrência (Sim): {total_sim}",
                f"  - Correspondência forte: {total_forte}",
                f"  - Correspondência parcial: {total_parcial}",
            ])
            relatorio_str = "\n".join(linhas_resumo)

            st.success(f"Concluído! {total_sim} ocorrência(s) em {total} arquivo(s).")
            st.text_area("Resultado", relatorio_str, height=260)

            st.download_button(
                "Baixar resumo (.txt)",
                data=relatorio_str.encode("utf-8"),
                file_name="resumo_limpo.txt",
                mime="text/plain",
            )

            if total_sim > 0:
                zip_path = os.path.join(tmpdir, "pdfs_encontrados.zip")
                with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                    for nome in sorted(os.listdir(pasta_achados)):
                        zf.write(os.path.join(pasta_achados, nome), arcname=nome)
                with open(zip_path, "rb") as zf:
                    st.download_button(
                        "Baixar PDFs encontrados (.zip)",
                        data=zf.read(),
                        file_name="pdfs_encontrados.zip",
                        mime="application/zip",
                    )