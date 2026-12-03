# Desenvolvimento da ETAPA 4: Gerenciamento de Memória
# Usa a Etapa 3 (simulador_seg.py)

import simulador_seg as seg

RAM_RESERVADA_KB = 4096     # área fixa: 4 MB
NUCLEO_KB = 1024            # núcleo base do SO: 1 MB
TAM_PAGINA = 4096           # bytes
NUM_MOLDURAS = 16           # RAM dinâmica: 16 x 4 KB = 64 KB

reservada = []      # blocos da área reservada: início (KB), tamanho (KB), nome (None = livre)
processos = {}      # nome -> dados do processo
molduras = []       # cada moldura guarda (processo, página) ou None
swap = []           # páginas que estão no disco: (processo, página)
tempo = 0           # contador de acessos
proximo_pid = 101
page_faults = 0
substituicoes = 0


def iniciar(estrategia, senha_root):
    global reservada, processos, molduras, swap, tempo, proximo_pid, page_faults, substituicoes
    seg.iniciar(estrategia, senha_root)
    reservada = [
        {"inicio": 0, "tamanho": NUCLEO_KB, "nome": "Núcleo Base do SO"},
        {"inicio": NUCLEO_KB, "tamanho": RAM_RESERVADA_KB - NUCLEO_KB, "nome": None},
    ]
    processos = {}
    molduras = [None] * NUM_MOLDURAS
    swap = []
    tempo = 0
    proximo_pid = 101
    page_faults = 0
    substituicoes = 0


def mb(kb):
    return f"{kb / 1024:.1f} MB"


# ---------- área reservada (alocação contígua) ----------
def blocos_livres():
    lista = []
    for b in reservada:
        if b["nome"] is None:
            lista.append(b)
    return lista


def maior_livre():
    maior = 0
    for b in blocos_livres():
        if b["tamanho"] > maior:
            maior = b["tamanho"]
    return maior


def total_livre():
    total = 0
    for b in blocos_livres():
        total += b["tamanho"]
    return total


def juntar_livres():
    i = 0
    while i < len(reservada) - 1:
        a = reservada[i]
        b = reservada[i + 1]
        if a["nome"] is None and b["nome"] is None:
            a["tamanho"] += b["tamanho"]
            reservada.pop(i + 1)
        else:
            i += 1


def alocar_reservada(nome, tamanho):
    # usa o primeiro espaço em que o processo cabe
    for i in range(len(reservada)):
        b = reservada[i]
        if b["nome"] is None and b["tamanho"] >= tamanho:
            inicio = b["inicio"]
            if b["tamanho"] > tamanho:
                resto = {"inicio": inicio + tamanho, "tamanho": b["tamanho"] - tamanho, "nome": None}
                reservada.insert(i + 1, resto)
            b["tamanho"] = tamanho
            b["nome"] = nome
            return inicio
    return None


def mostrar_mapa():
    livres = len(blocos_livres())
    n = 0
    for b in reservada:
        faixa = f"[{mb(b['inicio'])} - {mb(b['inicio'] + b['tamanho'])}]"
        if b["nome"] is not None:
            print(f"{faixa} : {b['nome']:<22} ({b['tamanho']} KB) [OCUPADO]")
        elif livres > 1:
            n += 1
            print(f"{faixa} : {'FRAGMENTO LIVRE ' + str(n):<22} ({b['tamanho']} KB) [LIVRE - LACUNA]")
        else:
            print(f"{faixa} : {'Bloco Livre Contíguo':<22} ({b['tamanho']} KB) [LIVRE]")


def mostrar_reservada():
    usado = RAM_RESERVADA_KB - total_livre()
    print(f"--- MAPA DA ÁREA CRÍTICA/RESERVADA DA RAM (Total: {RAM_RESERVADA_KB // 1024} MB - Alocação Fixa) ---")
    mostrar_mapa()
    print()
    print(f"Consumo da Área Reservada                : {usado} KB de {RAM_RESERVADA_KB} KB "
          f"({usado * 100 // RAM_RESERVADA_KB}%)")
    print()
    print("--- DIAGNÓSTICO DE FRAGMENTAÇÃO EXTERNA ---")
    livres = len(blocos_livres())
    print(f"Total de Memória Livre na Área Reservada : {total_livre()} KB ({mb(total_livre())})")
    print(f"Maior Bloco Contíguo Disponível          : {maior_livre()} KB ({mb(maior_livre())})")
    if livres > 1:
        print(f"Fragmentação Externa Detectada           : SIM ({livres} fragmentos não contíguos)")
        print(f"Status: Uma requisição contígua maior que {maior_livre()} KB falhará "
              f"por ausência de bloco único, mesmo com {total_livre()} KB livres.")
    else:
        print("Fragmentação Externa Detectada           : NÃO")


def memory_compact():
    if not seg.exigir_kernel("memory_compact"):
        return
    print("[EXECUTANDO COMPACTAÇÃO DA ÁREA RESERVADA DA RAM]")
    print("Realocando blocos contíguos para eliminar a fragmentação externa...")
    novo = []
    posicao = 0
    movidos = 0
    for b in reservada:
        if b["nome"] is None:
            continue
        if b["inicio"] != posicao:
            movidos += 1
            antes = f"[{mb(b['inicio'])} a {mb(b['inicio'] + b['tamanho'])}]"
            depois = f"[{mb(posicao)} a {mb(posicao + b['tamanho'])}]"
            print(f"- Mapeamento de '{b['nome']}': {antes} -> Ajustado para: {depois}")
        novo.append({"inicio": posicao, "tamanho": b["tamanho"], "nome": b["nome"]})
        posicao += b["tamanho"]
    if posicao < RAM_RESERVADA_KB:
        novo.append({"inicio": posicao, "tamanho": RAM_RESERVADA_KB - posicao, "nome": None})
    reservada[:] = novo
    if movidos == 0:
        print("Nenhum bloco precisou ser movido.")
    seg.registrar(f"memory_compact: {movidos} bloco(s) movido(s)")
    print()
    print("--- MAPA APÓS COMPACTAÇÃO ---")
    mostrar_mapa()
    print(f"Resultado: Fragmentação externa eliminada. Maior bloco contíguo: {maior_livre()} KB.")


# ---------- processos ----------
def create_process(nome, tamanho_kb, tipo="normal"):
    global proximo_pid
    if seg.sessao is None:
        print("Nenhum usuário autenticado. Faça login primeiro.")
        return
    if nome in processos:
        print(f"Erro: já existe um processo chamado '{nome}'.")
        return
    if tamanho_kb <= 0:
        print("Erro: o tamanho do processo deve ser maior que zero.")
        return
    if tipo not in ("critical", "normal"):
        print("Erro: o tipo deve ser 'critical' ou 'normal'.")
        return

    if tipo == "critical":
        if not seg.exigir_kernel("create_process (critical)"):
            return
        inicio = alocar_reservada(nome, tamanho_kb)
        if inicio is None:
            print(f"[FALHA] Não há bloco contíguo de {tamanho_kb} KB na Área Reservada.")
            print(f"Maior bloco contíguo: {maior_livre()} KB | Total livre: {total_livre()} KB")
            if total_livre() >= tamanho_kb:
                print("Causa: fragmentação externa. Execute memory_compact para juntar os espaços livres.")
            seg.registrar(f"create_process '{nome}' falhou: sem bloco contíguo de {tamanho_kb} KB")
            return
        processos[nome] = {"pid": proximo_pid, "tipo": tipo, "tamanho": tamanho_kb,
                           "dono": seg.sessao["usuario"]}
        proximo_pid += 1
        seg.registrar(f"Processo crítico '{nome}' criado ({tamanho_kb} KB)")
        print(f"- Alocado de forma contígua na Área Reservada: "
              f"[{mb(inicio)} até {mb(inicio + tamanho_kb)}] ({tamanho_kb} KB)")
        return

    # processo normal
    bytes_proc = tamanho_kb * 1024
    paginas = (bytes_proc + TAM_PAGINA - 1) // TAM_PAGINA
    print("[CRIAÇÃO DE PROCESSO NÃO CRÍTICO - MEMÓRIA VIRTUAL]")
    print(f"Tamanho do Processo : {tamanho_kb} KB ({bytes_proc} Bytes)")
    print(f"Tamanho da Página   : {TAM_PAGINA // 1024} KB ({TAM_PAGINA} Bytes)")
    print(f"Cálculo de Páginas  : {tamanho_kb} KB / {TAM_PAGINA // 1024} KB = "
          f"{bytes_proc / TAM_PAGINA:.1f} -> Requer {paginas} Página(s) Lógica(s).")
    print()
    print("--- ANÁLISE DE FRAGMENTAÇÃO INTERNA ---")
    tabela = []
    for p in range(paginas):
        usado = TAM_PAGINA
        if p == paginas - 1:
            usado = bytes_proc - p * TAM_PAGINA
        print(f"Página Lógica {p} : {usado} Bytes ocupados ({usado * 100 // TAM_PAGINA}%)")
        tabela.append({"moldura": None, "tempo": 0})
    desperdicio = paginas * TAM_PAGINA - bytes_proc
    if desperdicio > 0:
        print(f"Fragmentação Interna Total: {desperdicio} Bytes de desperdício na Página Lógica {paginas - 1}.")
    else:
        print("Fragmentação Interna Total: 0 Bytes.")
    print("Status: Tabela de Páginas gerada sem alocar molduras na RAM (Alocação por demanda).")
    processos[nome] = {"pid": proximo_pid, "tipo": tipo, "tamanho": tamanho_kb,
                       "dono": seg.sessao["usuario"], "tabela": tabela}
    proximo_pid += 1
    seg.registrar(f"Processo '{nome}' criado ({tamanho_kb} KB, {paginas} páginas)")


def terminate_process(nome):
    if seg.sessao is None:
        print("Nenhum usuário autenticado. Faça login primeiro.")
        return
    if nome not in processos:
        print(f"Erro: processo '{nome}' não encontrado.")
        return
    p = processos[nome]
    if p["tipo"] == "critical":
        if not seg.exigir_kernel("terminate_process (critical)"):
            return
        for b in reservada:
            if b["nome"] == nome:
                b["nome"] = None
                inicio = b["inicio"]
                tamanho = b["tamanho"]
        juntar_livres()
        del processos[nome]
        seg.registrar(f"Processo crítico '{nome}' encerrado")
        print(f"[ENCERRAMENTO DE PROCESSO CRÍTICO] Processo '{nome}' finalizado.")
        print(f"Área de {tamanho} KB no intervalo [{mb(inicio)} a {mb(inicio + tamanho)}] "
              f"liberada na Área Reservada da RAM.")
        return

    if seg.sessao["modo"] != seg.MODO_KERNEL and seg.sessao["usuario"] != p["dono"]:
        seg.negar(f"O usuário '{seg.sessao['usuario']}' não pode encerrar o processo '{nome}' "
                  f"(dono: '{p['dono']}').")
        return
    liberadas = 0
    for i in range(NUM_MOLDURAS):
        if molduras[i] is not None and molduras[i][0] == nome:
            molduras[i] = None
            liberadas += 1
    for item in list(swap):
        if item[0] == nome:
            swap.remove(item)
    del processos[nome]
    seg.registrar(f"Processo '{nome}' encerrado")
    print(f"[ENCERRAMENTO DE PROCESSO] Processo '{nome}' finalizado.")
    print(f"{liberadas} moldura(s) liberada(s) na RAM dinâmica e páginas removidas do Swap.")


# ---------- memória virtual: tradução, page fault e LRU ----------
def pagina_valida(nome, pagina):
    if nome not in processos or processos[nome]["tipo"] != "normal":
        print(f"Erro: processo normal '{nome}' não encontrado.")
        return False
    if pagina < 0 or pagina >= len(processos[nome]["tabela"]):
        print(f"Erro: o processo '{nome}' tem páginas de 0 a {len(processos[nome]['tabela']) - 1}.")
        return False
    return True


def translate_address(nome, pagina):
    if not pagina_valida(nome, pagina):
        return
    moldura = processos[nome]["tabela"][pagina]["moldura"]
    print("[TRADUÇÃO DE ENDEREÇO: PÁGINA LÓGICA -> MOLDURA FÍSICA]")
    if moldura is not None:
        print(f"Solicitação: Página Lógica {pagina} -> Mapeada na Moldura Física {moldura} (RAM Dinâmica) [HIT]")
    else:
        print(f"Solicitação: Página Lógica {pagina} -> NÃO está na RAM [MISS] "
              f"(um acesso causará Page Fault)")


def achar_moldura_livre():
    for i in range(NUM_MOLDURAS):
        if molduras[i] is None:
            return i
    return None


def escolher_vitima_lru():
    # página mais antiga (LRU)
    vitima = None
    menor = None
    for i in range(NUM_MOLDURAS):
        nome, pagina = molduras[i]
        t = processos[nome]["tabela"][pagina]["tempo"]
        if menor is None or t < menor:
            menor = t
            vitima = i
    return vitima


def execute_step(nome, pagina, instrucao="LOAD_DATA"):
    global tempo, page_faults, substituicoes
    if not pagina_valida(nome, pagina):
        return
    tempo += 1
    entrada = processos[nome]["tabela"][pagina]
    print("[CPU - REFERÊNCIA DE MEMÓRIA EM EXECUÇÃO]")
    print(f"{nome} executa '{instrucao}' e requisita acesso à Página Lógica {pagina}...")
    if entrada["moldura"] is not None:
        entrada["tempo"] = tempo
        print(f"- Consulta Tabela de Páginas -> Página Lógica {pagina} na Moldura Física "
              f"{entrada['moldura']} [HIT]")
        return

    page_faults += 1
    moldura = achar_moldura_livre()
    if moldura is not None:
        print(f"[PAGE FAULT]: Página Lógica {pagina} ausente na RAM, mas há moldura livre "
              f"(Moldura {moldura}). Não é preciso substituir página.")
    else:
        print(f"- Consulta Tabela de Páginas -> Página Lógica {pagina} NÃO ESTÁ NA RAM!")
        print()
        print(f"[PAGE FAULT DETECTADO]: Página Lógica {pagina} ausente na RAM!")
        substituicoes += 1
        moldura = escolher_vitima_lru()
        vnome, vpagina = molduras[moldura]
        ventrada = processos[vnome]["tabela"][vpagina]
        print("Memória RAM cheia. Executando Substituição de Página (Algoritmo LRU):")
        print(f"- Analisando histórico de acesso: Página Lógica {vpagina} do PID {processos[vnome]['pid']} "
              f"({vnome}) não é usada há {tempo - ventrada['tempo']} unidades de tempo (Mais antiga).")
        print(f"- Removendo Página Lógica {vpagina} do PID {processos[vnome]['pid']} da RAM "
              f"-> Salvando no Swap (Disco).")
        ventrada["moldura"] = None
        swap.append((vnome, vpagina))
    if (nome, pagina) in swap:
        swap.remove((nome, pagina))
        origem = "do Swap"
    else:
        origem = "do disco (primeiro acesso)"
    molduras[moldura] = (nome, pagina)
    entrada["moldura"] = moldura
    entrada["tempo"] = tempo
    print(f"- Carregando Página Lógica {pagina} de {nome} {origem} na Moldura Física {moldura} (RAM Dinâmica).")
    print(f"- Tabela de Páginas atualizada: Página Lógica {pagina} ---> Moldura Física {moldura}.")


def mostrar_virtual():
    print(f"--- MEMÓRIA VIRTUAL (RAM DINÂMICA: {NUM_MOLDURAS * TAM_PAGINA // 1024} KB, "
          f"{NUM_MOLDURAS} molduras de {TAM_PAGINA // 1024} KB) ---")
    ocupadas = 0
    for i in range(NUM_MOLDURAS):
        if molduras[i] is None:
            print(f"Moldura {i:02d} : [LIVRE]")
        else:
            nome, pagina = molduras[i]
            t = processos[nome]["tabela"][pagina]["tempo"]
            ocupadas += 1
            print(f"Moldura {i:02d} : {nome} (página {pagina}) | último acesso: t={t}")
    print()
    print("--- PROCESSOS NÃO CRÍTICOS ---")
    desperdicio_total = 0
    for nome in processos:
        p = processos[nome]
        if p["tipo"] != "normal":
            continue
        paginas = len(p["tabela"])
        na_ram = 0
        for e in p["tabela"]:
            if e["moldura"] is not None:
                na_ram += 1
        no_swap = 0
        for item in swap:
            if item[0] == nome:
                no_swap += 1
        desperdicio = paginas * TAM_PAGINA - p["tamanho"] * 1024
        desperdicio_total += desperdicio
        print(f"PID {p['pid']} {nome:<14} {p['tamanho']} KB | {paginas} páginas: "
              f"{na_ram} na RAM, {no_swap} no Swap | fragmentação interna: {desperdicio} Bytes")
    print()
    print("--- OCUPAÇÃO DA MEMÓRIA VIRTUAL ---")
    print(f"Molduras ocupadas          : {ocupadas} de {NUM_MOLDURAS} ({ocupadas * 100 // NUM_MOLDURAS}%)")
    print(f"Páginas no Swap (disco)    : {len(swap)}")
    print(f"Page faults até agora      : {page_faults}")
    print(f"Substituições (LRU)        : {substituicoes}")
    print(f"Fragmentação interna total : {desperdicio_total} Bytes")


def memory_status(area="tudo"):
    if area not in ("reservada", "virtual", "tudo"):
        print("Erro: use 'reservada', 'virtual' ou 'tudo'.")
        return
    if area == "reservada" or area == "tudo":
        mostrar_reservada()
    if area == "tudo":
        print()
    if area == "virtual" or area == "tudo":
        mostrar_virtual()


# ---------- demonstração ----------
if __name__ == "__main__":
    iniciar("indexada", "root123")
    seg.login("root", "root123")
    seg.criar_grupo("devs")
    seg.criar_usuario("carlos", "carlos123", "devs")

    print("\n=== Exemplo 4.1: Área Reservada (alocação contígua) ===")
    print("> create_process --name Kernel_DiskDriver --size 512KB --type critical")
    create_process("Kernel_DiskDriver", 512, "critical")
    print("\n> create_process --name Kernel_NetDriver --size 1024KB --type critical")
    create_process("Kernel_NetDriver", 1024, "critical")
    print("\n> create_process --name Kernel_CryptoEngine --size 512KB --type critical")
    create_process("Kernel_CryptoEngine", 512, "critical")
    print("\n> terminate_process --name Kernel_NetDriver")
    terminate_process("Kernel_NetDriver")
    print("\n> memory_status --reserved")
    memory_status("reservada")
    print("\n> create_process --name Kernel_Video --size 1536KB --type critical")
    create_process("Kernel_Video", 1536, "critical")
    print("\n> memory_compact --reserved")
    memory_compact()
    print("\n> create_process --name Kernel_Video --size 1536KB --type critical")
    create_process("Kernel_Video", 1536, "critical")
    seg.logout()

    print("\n=== Exemplo 4.2: Memória Virtual (paginação e LRU) ===")
    print("> login --user carlos")
    seg.login("carlos", "carlos123")
    print("\n> create_process --name Kernel_Teste --size 128KB --type critical (usuário comum)")
    create_process("Kernel_Teste", 128, "critical")
    print("\n> create_process --name App_Navegador --size 10KB --type normal")
    create_process("App_Navegador", 10, "normal")
    create_process("App_Editor", 20, "normal")
    create_process("App_Player", 24, "normal")
    create_process("App_Jogo", 12, "normal")

    print("\n> translate_address --process App_Navegador --page 1")
    translate_address("App_Navegador", 1)

    print("\n--- acessos até encher a RAM dinâmica ---")
    for p in range(3):
        execute_step("App_Navegador", p)
    for p in range(5):
        execute_step("App_Editor", p)
    for p in range(6):
        execute_step("App_Player", p)
    for p in range(2):
        execute_step("App_Jogo", p)

    print("\n--- reacessa a página 1 do Navegador (fica mais recente) ---")
    execute_step("App_Navegador", 1)

    print("\n> execute_step --process App_Jogo --instruction \"LOAD_DATA Página 2\" (RAM cheia)")
    execute_step("App_Jogo", 2, "LOAD_DATA")

    print("\n> translate_address --process App_Navegador --page 0")
    translate_address("App_Navegador", 0)
    print("\n> execute_step --process App_Navegador (página 0 volta do Swap)")
    execute_step("App_Navegador", 0)

    print("\n> memory_status --virtual")
    memory_status("virtual")
    seg.logout()

    print("\n> login --user root")
    seg.login("root", "root123")
    print("\n> memory_status")
    memory_status("reservada")
    print()
    seg.mostrar_log()
