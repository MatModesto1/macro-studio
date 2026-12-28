<div align="center">

# Macro Studio

**Aplicativo desktop para Windows de gravação e edição visual de macros com scroll do mouse, reconhecimento de imagens (`OpenCV`), Modo Debug seguro e execução em segundo plano (`PostMessageW`).**

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Windows](https://img.shields.io/badge/Windows-10%20%2F%2011-0078D6?style=for-the-badge&logo=windows&logoColor=white)
![OpenCV](https://img.shields.io/badge/OpenCV-4.12-5C3EE8?style=for-the-badge&logo=opencv&logoColor=white)
![Tests](https://github.com/MatModesto1/macro-studio/actions/workflows/tests.yml/badge.svg?style=for-the-badge)
![Release](https://img.shields.io/badge/Release-v1.0.0-3B82F6?style=for-the-badge)
![License](https://img.shields.io/badge/Licen%C3%A7a-MIT-94A3B8?style=for-the-badge)

[Download (.exe)](https://github.com/MatModesto1/macro-studio/releases/tag/v1.0.0) • [Guia Visual](#-guia-visual-da-interface) • [Modo Debug](#-modo-debug-calibragem-segura) • [Segundo Plano](#-modo-segundo-plano-multi-monitor) • [Exemplo de Fluxo](#-exemplo-prático-auto-refresh-de-loja)

<br />

<img src="docs/images/macro-studio-main.png" alt="Interface principal do Macro Studio" width="880" />

</div>

---

## Sobre o Projeto

O **Macro Studio** é uma ferramenta geral de automação visual para Windows. Ele combina **gravador global de ações (`F8`)**, **editor visual de fluxos condicionais**, **scroll nativo do mouse**, **busca de imagens na tela com `OpenCV`**, **Modo Debug com simulação sem clicar (`Dry Run`)** e **Modo Segundo Plano (`PostMessageW`)** para rodar uma macro em um monitor enquanto você utiliza o outro livremente.

---

## Principais Recursos

- **Gravador global (`F8`):** captura cliques, arrastos (`>= 15 px`), **scroll do mouse** (agrupado por direção), teclas e pausas entre ações.
- **Editor visual de fluxos:** adicione, edite, reordene (`↑`/`↓`), duplique, remova, salve e abra fluxos completos em JSON (`macros/`).
- **Scroll do mouse nativo:** suporta rolagem vertical para cima/baixo via `MOUSEEVENTF_WHEEL` (Modo Normal) ou `WM_MOUSEWHEEL` (Modo Segundo Plano), com quantidade de cliques da roda e coordenada alvo opcional.
- **Reconhecimento de imagens (`OpenCV matchTemplate`):**
  - Recorte qualquer ícone/botão direto da tela (**Capturar Imagem** → `templates/*.png`).
  - Ajuste fino de **Confiança (%)**, **Timeout (ms)** e **Offset X/Y** (clique deslocado do centro da imagem).
  - Regras condicionais para **Se encontrar** e **Se NÃO achar**: `Continuar`, `Parar macro` ou `Pular próximos N passos`.
  - Leitura de imagens compatível com caminhos acentuados/Unicode no Windows.
- **Modo Debug seguro:** teste 1 etapa isolada (`▶ Testar 1 Passo`), simule o fluxo inteiro sem enviar cliques reais (`Dry Run`), avance passo a passo com **`F9`** e veja overlays visuais de acerto e melhor candidato.
- **Progresso de loops:** quando o número de repetições é finito (ex.: `50`), exibe e registra em tempo real `Loops: 12/50 (faltam 38) • Imagens: 4`.
- **Modo Segundo Plano e Filtro por Monitor:** clique em **Capturar Janela** para operar via `PostMessageW` sem mover o cursor físico, ou restrinja o Modo Normal a um monitor específico com pausa automática ao sair dele.
- **Variação aleatória (`Jitter ± ms`):** suaviza pausas e esperas entre ações.

---

## Guia Visual da Interface

<p align="center">
  <img src="docs/images/macro-studio-guide.png" alt="Guia visual anotado do Macro Studio" width="900" />
</p>

| Nº | Área | Descrição |
| :-: | --- | --- |
| **1** | **Fluxos, Modelo e Status** | Dê nome à macro, abra/salve arquivos `.json`, carregue o **Modelo: Auto Refresh Loja** e acompanhe o status (`PARADO`, `EXECUTANDO`, `2º PLANO`, `SIMULANDO`, `DEBUG`, `GRAVANDO` ou `PAUSADO`). |
| **2** | **Passos, Loops e Gravador** | Tabela visual de etapas com contador de progresso (`Loops: X/Y (faltam Z)`), edição/ordenação, botão **Gravar Ações (`F8`)** e **Testar 1 Passo**. |
| **3** | **Modo 2º Plano e Monitor** | Selecione o modo (`Normal` ou `Segundo plano`), clique em **Capturar Janela** para travar o `HWND` alvo e escolha o monitor de busca de imagens. |
| **4** | **Debug Seguro (`F9` / `Dry Run`)** | Ative **Modo Passo a Passo (`F9`)** para avançar etapa por etapa ou **Simular sem clicar (`Dry Run`)** para validar regras sem alterar nada na tela. |
| **5** | **Templates OpenCV e Teste** | Gerencie os recortes em `templates/*.png`, capture novas regiões da tela e clique em **Testar na Tela** para ver o destaque visual imediato. |
| **6** | **Log ao Vivo e Controles** | Exibe cada etapa executada, `%` de similaridade do OpenCV e desvios acionados. Botões grandes **Executar (`F6`)**, **Próximo Passo (`F9`)** e **Parar (`F6`)**. |

---

## Editor de Passos & Reconhecimento de Imagem

Ao adicionar ou dar duplo clique em uma etapa, o editor exibe dinamicamente os campos do tipo escolhido:

<p align="center">
  <img src="docs/images/macro-studio-step-editor.png" alt="Editor de passo de imagem no Macro Studio" width="540" />
</p>

### Tipos de Ação Suportados

| Tipo | Descrição |
| --- | --- |
| **Clicar** | Clique simples ou duplo (`Esquerdo`, `Direito` ou `Meio`) em `(X, Y)` capturado na tela |
| **Scroll** | Rolagem vertical (`Baixo` ou `Cima`) por `N` cliques da roda, no cursor atual ou em `(X, Y)` |
| **Arrastar** | Arrasto suave de `(X, Y)` até `(X2, Y2)` com duração configurável |
| **Tecla** | Pressiona teclas (`ENTER`, `ESC`, `SPACE`, `TAB`, setas, `F1`–`F12`, `A`–`Z`, `0`–`9`, etc.) |
| **Esperar** | Pausa em milissegundos (com variação opcional `Jitter ± ms`) |
| **Imagem** | Busca template PNG via `OpenCV` com `Confiança (%)`, `Timeout`, `Offset X/Y` e condicionais (`Continuar`, `Parar` ou `Pular N`) |

### Atalhos Globais

| Atalho | Ação |
| :---: | --- |
| **`F6`** | Executar / parar a macro |
| **`F8`** | Iniciar / parar gravação de ações |
| **`F9`** | Avançar para o próximo passo no **Modo Passo a Passo** |
| **`ESC`** | Parar execução ou gravação imediatamente |

---

## Modo Debug (Calibragem Segura)

Antes de rodar loops longos, você pode validar cada etapa com total segurança:

- **`▶ Testar 1 Passo`:** executa apenas a etapa selecionada na tabela.
- **`Simular sem clicar (Dry Run)`:** busca as imagens reais na tela, segue desvios (`Pular`/`Parar`), registra tudo no **Log ao Vivo** e desenha os alvos visuais — **sem enviar nenhum clique, scroll ou tecla real**.
- **`Modo Passo a Passo (F9)`:** pausa após cada etapa (`● DEBUG (AGUARDANDO F9)`) destacando qual será o próximo passo.
- **Feedback visual colorido na tela:**
  - **Retângulo verde + mira vermelha:** imagem encontrada acima da confiança mínima e ponto exato do clique (já com `Offset X/Y`).
  - **Retângulo amarelo/âmbar:** melhor candidato encontrado abaixo da confiança mínima (mostra a `%` no log para ajudar a ajustar limiar ou recorte).
  - **Mira azul ciano:** indica onde ocorrerá um clique, scroll ou arrasto durante a simulação/debug.

---

## Modo Segundo Plano (Multi-Monitor)

1. Deixe o aplicativo/jogo alvo **visível no Monitor 1** (sem minimizar nem cobrir com outra janela, para o `OpenCV` enxergar a tela).
2. Clique em **`Capturar Janela`** e dê um clique dentro da janela alvo.
   - O Macro Studio salva o `HWND`, ativa automaticamente **`Segundo plano (Não move o cursor)`** e aponta o **Monitor alvo** para o monitor onde a janela está.
3. Pressione **`F6`** e utilize o Monitor 2 normalmente enquanto cliques, scroll (`WM_MOUSEWHEEL`), arrastos e teclas vão direto para a janela capturada via `PostMessageW`.

> **Observações:**
> - Se alguma tela específica ignorar `WM_MOUSEWHEEL` em segundo plano, substitua o passo de scroll por um passo **Arrastar** (que também funciona via `PostMessageW`).
> - Se o app alvo estiver aberto como **Administrador**, abra o Macro Studio como Administrador também.
> - Handles de janela (`HWND`) não persistem entre sessões no Windows; ao reabrir o app, clique novamente em **Capturar Janela**.

---

## Exemplo Prático: Auto Refresh de Loja

O botão **Modelo: Auto Refresh Loja** carrega um fluxo condicional pronto para lojas com lista rolável (ex.: Secret Shop do *Epic Seven* na Steam):

```mermaid
flowchart TD
    A["1. Buscar covenant.png (topo)"] -->|Encontrou| B["Clicar Buy (offset X) → Esperar → confirmar_compra.png"]
    A -->|Não encontrou| C["Pular 2 passos"]
    B --> D["4. Buscar mystic.png (topo)"]
    C --> D
    D -->|Encontrou| E["Clicar Buy (offset X) → Esperar → confirmar_compra.png"]
    D -->|Não encontrou| F["Pular 2 passos"]
    E --> G["7. Scroll para baixo (lista)"]
    F --> G
    G --> H["8–13. Checar covenant.png e mystic.png (parte de baixo)"]
    H --> I{"14. sem_skystone.png?"}
    I -->|Sim| J["Parar macro"]
    I -->|Não| K["15–16. Clicar refresh.png → confirmar_refresh.png"]
```

### Passos rápidos para configurar
1. Em **Imagens (`templates/*.png`)**, clique em **Capturar Imagem** e recorte: `covenant.png`, `mystic.png`, `confirmar_compra.png`, `refresh.png`, `confirmar_refresh.png` (e opcionalmente `sem_skystone.png`).
2. Dê duplo clique nos passos `Achar Covenant` e `Achar Mystic` e use **Testar** ajustando **Offset X** até a mira vermelha cair sobre o botão **Buy** daquela linha.
3. Ajuste o passo **Scroll** (direção `Baixo` e quantidade de cliques da roda) ou use **Arrastar** se preferir.
4. Valide tudo com **`Simular sem clicar (Dry Run)`** e **`▶ Testar 1 Passo`** antes de rodar com **`F6`**.

> *Aviso:* automatizar ações em jogos online pode violar os Termos de Uso do jogo; utilize por sua conta e risco.

---

## Estrutura do Projeto

```text
macro-studio/
├── .github/workflows/
│   └── tests.yml                   # CI: instala deps e roda testes no Windows
├── assets/
│   └── icon.ico                    # Ícone multi-resolução do app e do .exe
├── docs/images/
│   ├── macro-studio-main.png       # Print real da janela principal
│   ├── macro-studio-guide.png      # Guia visual anotado
│   └── macro-studio-step-editor.png# Print do editor de passos de imagem
├── macro_studio/
│   ├── __init__.py                 # Versão do pacote
│   ├── engine.py                   # Execução condicional, debug, loops e segundo plano
│   ├── models.py                   # MacroStep, MacroWorkflow, ClickMode e exemplo pronto
│   ├── recorder.py                 # Gravador global (F8) com agrupamento de scroll
│   ├── ui.py                       # Interface dark mode e overlays multi-monitor
│   ├── vision.py                   # Captura all_screens e cv2.matchTemplate Unicode-safe
│   └── win32_io.py                 # Win32 ctypes: SendInput, PostMessageW, WM_MOUSEWHEEL
├── macros/                         # Fluxos JSON locais do usuário (ignorados no Git)
├── templates/                      # Recortes PNG locais do usuário (ignorados no Git)
├── tests/
│   └── test_macro_studio.py        # 18 testes unitários (sem cliques reais)
├── Iniciar Macro Studio.bat        # Atalho para abrir sem janela de terminal
├── LICENSE                         # Licença MIT
├── main.py                         # Ponto de entrada (suporta --smoke-test)
├── README.md
├── requirements.txt                # Dependências de execução
└── requirements-dev.txt            # Dependências de desenvolvimento / PyInstaller
```

---

## Download ou Execução pelo Código-Fonte

### Executável standalone (Windows)

1. Baixe `MacroStudio.exe` na [Release v1.0.0](https://github.com/MatModesto1/macro-studio/releases/tag/v1.0.0).
2. Ao abrir, as pastas **`macros/`** e **`templates/`** são criadas automaticamente **na mesma pasta onde o `.exe` estiver** (se você já usou o código-fonte, basta copiar essas duas pastas para o lado do `.exe`).

### Pelo código-fonte (Python 3.11+)

```powershell
git clone https://github.com/MatModesto1/macro-studio.git
cd macro-studio
python -m pip install -r requirements.txt
python main.py
```

Ou dê um duplo clique em `Iniciar Macro Studio.bat`.

---

## Testes

Os testes usam backends simulados em memória (**não movem nem clicam no mouse real**):

```powershell
python -m unittest discover -s tests -v
```

Smoke test da interface gráfica:

```powershell
python main.py --smoke-test
```

---

## Gerar o Executável (`.exe`)

```powershell
python -m pip install -r requirements-dev.txt
python -m PyInstaller --noconfirm --clean --onefile --windowed --name MacroStudio --icon assets/icon.ico --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 main.py
```

O executável será gerado em `dist\MacroStudio.exe`.

---

## Licença

Distribuído sob a licença **MIT**. Veja [LICENSE](LICENSE) para mais detalhes.
