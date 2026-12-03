# Desenvolvimento da ETAPA 5: Gerenciamento de Processos e Concorrência
# Usa a Etapa 4 (simulador_mem.py)

import contextlib
import io
import random

import simulador_mem as mem
import simulador_seg as seg

TRANSICOES = {
    "NOVO": ["PRONTO"],
    "PRONTO": ["EXECUTANDO"],
    "EXECUTANDO": ["PRONTO", "BLOQUEADO", "CONCLUÍDO"],
    "BLOQUEADO": ["PRONTO"],
    "CONCLUÍDO": [],
}
PROB_SYSCALL = 30       # chance (%) por passo

procs = []      # todos os processos
mutexes = {}    # nome -> dono e fila de espera
t = 0           # tempo (ms)
ordem = 0       # ordem na fila de pronto
ultimo_pid = None
trocas = 0
ocupado = 0     # ms de CPU usados


def iniciar(estrategia, senha_root):
    global procs, mutexes, t, ordem, ultimo_pid, trocas, ocupado
    mem.iniciar(estrategia, senha_root)
    procs = []
    mutexes = {}
    t = 0
    ordem = 0
    ultimo_pid = None
    trocas = 0
    ocupado = 0


# ---------- utilitários ----------
def silencio(funcao, *args):
    # esconde os prints da Etapa 4
    saida = io.StringIO()
    with contextlib.redirect_stdout(saida):
        resultado = funcao(*args)
    return resultado, saida.getvalue()


def achar(nome):
    for p in procs:
        if p["nome"] == nome:
            return p
    return None


def chave_ordem(p):
    return p["ordem"]


def chave_fim(p):
    return p["fim"]


def rotulo(prioridade):
    if prioridade == 1:
        return "Alta"
    if prioridade == 2:
        return "Baixa"
    return f"Nível {prioridade}"


def ler_syscall(texto):
    if texto is None:
        return None
    if texto == "random":
        return {"modo": "aleatorio", "nome": "read_disk", "instante": 0, "duracao": 0, "feita": False}
    try:
        nome = texto.split(" at ")[0].strip()
        resto = texto.split(" at ")[1]
        instante = int(resto.split("ms")[0])
        duracao = int(resto.split("duration:")[1].split("ms")[0])
    except (IndexError, ValueError):
        raise ValueError('use "read_disk at 3ms (duration: 4ms)" ou "random"')
    return {"modo": "tempo", "nome": nome, "instante": instante, "duracao": duracao, "feita": False}


# ---------- ciclo de vida ----------
def mudar_estado(p, novo):
    if novo not in TRANSICOES[p["estado"]]:
        print(f"Erro: transição inválida {p['estado']} -> {novo} (PID {p['pid']}).")
        return False
    p["estado"] = novo
    return True


def ficar_pronto(p, fim_da_fila=False):
    global ordem
    mudar_estado(p, "PRONTO")
    p["pronto_desde"] = t
    if fim_da_fila:
        p["ordem"] = ordem
        ordem += 1


def despachar(p):
    global ultimo_pid, trocas
    p["espera"] += t - p["pronto_desde"]
    if ultimo_pid is not None and ultimo_pid != p["pid"]:
        trocas += 1
    ultimo_pid = p["pid"]
    mudar_estado(p, "EXECUTANDO")


def concluir(p):
    mudar_estado(p, "CONCLUÍDO")
    p["fim"] = t
    seg.registrar(f"Processo '{p['nome']}' (PID {p['pid']}) concluído em t={t}ms")


def liberar_bloqueados():
    # E/S terminou: BLOQUEADO -> PRONTO
    linhas = []
    for p in procs:
        if p["estado"] == "BLOQUEADO" and p["desbloqueio"] <= t:
            p["bloqueado"] += t - p["bloq_inicio"]
            ficar_pronto(p, True)
            linhas.append(f"[{t}ms]       Evento E/S: PID {p['pid']} encerra {p['syscall']['nome']} "
                          f"-> Estado BLOQUEADO -> PRONTO")
    return linhas


def create_process(nome, burst, prioridade, tipo="normal", syscall=None, paginas=None, tamanho_kb=None):
    global ordem
    if seg.sessao is None:
        print("Nenhum usuário autenticado. Faça login primeiro.")
        return
    if achar(nome) is not None:
        print(f"Erro: já existe um processo chamado '{nome}'.")
        return
    if burst < 1 or prioridade < 1:
        print("Erro: burst e prioridade devem ser maiores que zero.")
        return
    if tipo not in ("critical", "normal"):
        print("Erro: o tipo deve ser 'critical' ou 'normal'.")
        return
    try:
        sc = ler_syscall(syscall)
    except ValueError as e:
        print("Erro:", e)
        return
    if sc is not None and sc["modo"] == "tempo":
        if sc["instante"] < 1 or sc["instante"] >= burst or sc["duracao"] < 1:
            print("Erro: a syscall deve ocorrer entre 1ms e o fim do burst, com duração maior que zero.")
            return

    if tipo == "normal":
        if paginas is None:
            paginas = [0, 1]
        if len(paginas) == 0 or min(paginas) < 0:
            print("Erro: a lista de páginas deve ter números maiores ou iguais a zero.")
            return
        if tamanho_kb is None:
            tamanho_kb = (max(paginas) + 1) * mem.TAM_PAGINA // 1024
        if (max(paginas) + 1) * mem.TAM_PAGINA > tamanho_kb * 1024:
            print("Erro: a lista usa páginas além do tamanho do processo.")
            return
    else:
        paginas = []
        if tamanho_kb is None:
            tamanho_kb = 64

    # aloca a memória pela Etapa 4
    texto = silencio(mem.create_process, nome, tamanho_kb, tipo)[1]
    if nome not in mem.processos:
        print(texto, end="")
        return

    p = {"pid": mem.processos[nome]["pid"], "nome": nome, "burst": burst, "restante": burst,
         "prioridade": prioridade, "tipo": tipo, "estado": "NOVO", "chegada": t,
         "syscall": sc, "paginas": paginas, "ref": 0, "usado": 0, "ordem": ordem,
         "pronto_desde": t, "espera": 0, "bloqueado": 0, "bloq_inicio": 0, "desbloqueio": 0,
         "fim": None, "threads": {}}
    ordem += 1
    procs.append(p)
    print(f"[CRIAÇÃO DE PROCESSO] PID: {p['pid']} | Nome: {nome} | "
          f"Prioridade: {prioridade} ({rotulo(prioridade)}) | Tipo: {tipo} | Burst: {burst}ms")
    if tipo == "normal":
        print("Alocação     : Memória Virtual Paginada (Tabela de Páginas criada)")
    else:
        print(f"Alocação     : Área Reservada, alocação contígua ({tamanho_kb} KB)")
    if sc is None:
        print("Syscall/I/O  : Nenhuma")
    elif sc["modo"] == "aleatorio":
        print("Syscall/I/O  : Evento Aleatório Habilitado")
    else:
        print(f"Syscall/I/O  : Agendada para t={sc['instante']}ms (Duração do Bloqueio: {sc['duracao']}ms)")
    mudar_estado(p, "PRONTO")
    print("Estado Inicial: NOVO -> PRONTO")
    seg.registrar(f"Processo '{nome}' (PID {p['pid']}) pronto: burst {burst}ms, prioridade {prioridade}")


# ---------- execução: páginas e syscalls ----------
def referenciar_pagina(p, mostrar, acessos):
    pagina = p["paginas"][p["ref"] % len(p["paginas"])]
    p["ref"] += 1
    entrada = mem.processos[p["nome"]]["tabela"][pagina]
    presente = entrada["moldura"] is not None
    vitima = None
    if not presente and mem.achar_moldura_livre() is None:
        f = mem.escolher_vitima_lru()
        vnome, vpagina = mem.molduras[f]
        vtempo = mem.processos[vnome]["tabela"][vpagina]["tempo"]
        vitima = (vpagina, mem.processos[vnome]["pid"], t - vtempo)
    mem.tempo = t - 1       # a Etapa 4 soma 1
    silencio(mem.execute_step, p["nome"], pagina)
    moldura = entrada["moldura"]
    if presente:
        estado = "HIT"
        if mostrar:
            print(f"CPU acessa: Página Lógica {pagina:02d} -> [RAM: Moldura {moldura:02d} - HIT] "
                  f"| Histórico LRU: Pág {pagina:02d} atualizada (t={t}ms)")
    else:
        estado = "PAGE FAULT (NEW)"
        if mostrar:
            print(f"CPU acessa: Página Lógica {pagina:02d} -> [PAGE FAULT!]")
            if vitima is not None:
                print(f"Substituição LRU: Página Lógica {vitima[0]:02d} do PID {vitima[1]} "
                      f"(não usada há {vitima[2]}ms) removida para o Swap.")
            print(f"Página Lógica {pagina:02d} alocada na Moldura {moldura:02d}.")
    acessos.append((moldura, f"PID {p['pid']} / P{pagina}", estado, t))


def executar_passo(p, mostrar, acessos):
    global t, ocupado
    t += 1
    ocupado += 1
    p["restante"] -= 1
    p["usado"] += 1
    if p["tipo"] == "normal":
        referenciar_pagina(p, mostrar, acessos)
    elif mostrar:
        print("CPU executa processo crítico (Área Reservada, sem paginação).")


def checar_syscall(p):
    # devolve as linhas da syscall se bloqueou, ou lista vazia
    s = p["syscall"]
    if s is None or s["feita"]:
        return []
    if s["modo"] == "tempo":
        disparar = p["usado"] == s["instante"]
    else:
        disparar = random.randint(1, 100) <= PROB_SYSCALL
    if not disparar:
        return []
    s["feita"] = True
    if s["modo"] == "aleatorio":
        s["duracao"] = random.randint(2, 4)
        origem = f"disparada por evento aleatório em t={t}ms"
    else:
        origem = f"agendada para t={s['instante']}ms"
    mudar_estado(p, "BLOQUEADO")
    p["bloq_inicio"] = t
    p["desbloqueio"] = t + s["duracao"]
    seg.registrar(f"PID {p['pid']} bloqueado por E/S ('{s['nome']}') até t={p['desbloqueio']}ms")
    return [f"[SYSCALL DETECTADA]: PID {p['pid']} atingiu a syscall '{s['nome']}' ({origem})!",
            "- Mudança de Estado: EXECUTANDO -> BLOQUEADO (E/S de Disco).",
            f"- Tempo de Retorno Previsto do Bloqueio: {s['duracao']}ms (Desbloqueio em t={p['desbloqueio']}ms).",
            "- CPU liberada -> Escalonador seleciona próximo processo da Fila de Pronto."]


def tabela_ram(linhas):
    borda = "+------------------+---------------+-------------------+---------------------+"
    print("[RESUMO DA GERÊNCIA DE MEMÓRIA (RAM DINÂMICA)]")
    print(borda)
    print("| Moldura RAM (F)  | Processo/Pág  | Estado de Acesso  | Último Acesso (LRU) |")
    print(borda)
    for moldura, proc, estado, ultimo in linhas:
        nome_moldura = "Moldura " + format(moldura, "02d")
        print(f"| {nome_moldura:^16} | {proc:^13} | {estado:^17} | {'t = ' + str(ultimo) + ' ms':^19} |")
    print(borda)


def run_simulation(nome, steps=1):
    p = achar(nome)
    if p is None:
        print(f"Erro: processo '{nome}' não encontrado.")
        return
    if p["estado"] != "PRONTO":
        print(f"Erro: o processo '{nome}' está {p['estado']}; só é possível executar um processo PRONTO.")
        return
    if steps < 1:
        print("Erro: o número de passos deve ser maior que zero.")
        return
    despachar(p)
    acessos = []
    for i in range(1, steps + 1):
        print()
        print(f"--- STEP {i} (t={t + 1}ms) | Executando PID {p['pid']} ---")
        executar_passo(p, True, acessos)
        extras = []
        if p["restante"] == 0:
            concluir(p)
            extras.append(f"[t={t}ms] PID {p['pid']} CONCLUÍDO!")
        else:
            extras = checar_syscall(p)
        eventos = liberar_bloqueados()
        if len(extras) > 0 or len(eventos) > 0:
            print()
        for linha in extras + eventos:
            print(linha)
        if p["estado"] != "EXECUTANDO":
            break
    if p["estado"] == "EXECUTANDO":
        ficar_pronto(p)
    # uma linha por moldura (vale o último acesso)
    linhas = []
    for a in acessos:
        for antiga in list(linhas):
            if antiga[0] == a[0]:
                linhas.remove(antiga)
        linhas.append(a)
    if len(linhas) > 0:
        print()
        tabela_ram(linhas)


# ---------- threads e mutex ----------
def create_thread(processo, nome):
    p = achar(processo)
    if p is None:
        print(f"Erro: processo '{processo}' não encontrado.")
        return
    if nome in p["threads"]:
        print(f"Erro: a thread '{nome}' já existe no processo '{processo}'.")
        return
    p["threads"][nome] = "PRONTO"
    print(f"Thread {nome} criada no PID {p['pid']} ({processo}). Estado: PRONTO")


def mutex_lock(processo, thread, mutex):
    p = achar(processo)
    if p is None or thread not in p["threads"]:
        print("Erro: processo ou thread não encontrado.")
        return
    if mutex not in mutexes:
        mutexes[mutex] = {"dono": None, "fila": []}
    m = mutexes[mutex]
    print(f"[t={t}ms] Thread {thread} (PID {p['pid']}) tenta acessar Região Crítica ('{mutex}').")
    if m["dono"] is None:
        m["dono"] = (processo, thread)
        p["threads"][thread] = "EXECUTANDO"
        print(f"        Mutex [LIVRE] -> {thread} adquire o Mutex [BLOQUEADO].")
    else:
        m["fila"].append((processo, thread))
        p["threads"][thread] = "BLOQUEADO"
        print(f"        Mutex [BLOQUEADO por {m['dono'][1]}]!")
        print()
        print(f"        - Mudança de Estado de {thread}: EXECUTANDO -> BLOQUEADO (Aguardando Mutex).")
        seg.registrar(f"Thread {thread} (PID {p['pid']}) bloqueada aguardando o mutex '{mutex}'")


def mutex_unlock(processo, thread, mutex):
    if mutex not in mutexes or mutexes[mutex]["dono"] != (processo, thread):
        print(f"Erro: a thread {thread} de '{processo}' não é dona do mutex '{mutex}'.")
        return
    m = mutexes[mutex]
    print(f"[t={t}ms] Thread {thread} (PID {achar(processo)['pid']}) libera o Mutex ('{mutex}').")
    achar(processo)["threads"][thread] = "PRONTO"
    if len(m["fila"]) == 0:
        m["dono"] = None
        print("        Mutex [LIVRE].")
    else:
        proximo = m["fila"].pop(0)
        m["dono"] = proximo
        achar(proximo[0])["threads"][proximo[1]] = "PRONTO"
        print(f"        - Mutex passa para {proximo[1]}: BLOQUEADO -> PRONTO (agora é dono do Mutex).")


# ---------- escalonador: prioridades + Round-Robin ----------
def escolher():
    melhor = None
    for p in procs:
        if p["estado"] != "PRONTO":
            continue
        if melhor is None or (p["prioridade"], p["ordem"]) < (melhor["prioridade"], melhor["ordem"]):
            melhor = p
    return melhor


def mais_prioritario_pronto(p):
    for outro in procs:
        if outro["estado"] == "PRONTO" and outro["prioridade"] < p["prioridade"]:
            return outro
    return None


def mostrar_fila_pronto():
    print("Fila de Pronto Inicial:")
    niveis = []
    for p in procs:
        if p["estado"] == "PRONTO" and p["prioridade"] not in niveis:
            niveis.append(p["prioridade"])
    niveis.sort()
    for n in niveis:
        fila = []
        for p in sorted(procs, key=chave_ordem):
            if p["estado"] == "PRONTO" and p["prioridade"] == n:
                fila.append(f"PID {p['pid']} (Burst {p['restante']}ms)")
        print(f"- Prioridade {n} ({rotulo(n)}): [{', '.join(fila)}]")


def schedule(quantum):
    global t
    if quantum < 1:
        print("Erro: o quantum deve ser maior que zero.")
        return
    pendentes = 0
    for p in procs:
        if p["estado"] != "CONCLUÍDO":
            pendentes += 1
    if pendentes == 0:
        print("Nenhum processo para escalonar.")
        return
    print(f"[ESCALONADOR] Algoritmo: Priority_RR | Quantum: {quantum}ms")
    mostrar_fila_pronto()
    print()
    print("--- LINHA DO TEMPO DA CPU ---")
    ocioso_desde = None
    while True:
        pendentes = 0
        for p in procs:
            if p["estado"] != "CONCLUÍDO":
                pendentes += 1
        if pendentes == 0:
            break
        p = escolher()
        if p is None:
            # ninguém pronto: espera uma E/S
            if ocioso_desde is None:
                ocioso_desde = t
            t += 1
            for linha in liberar_bloqueados():
                print(linha)
            continue
        if ocioso_desde is not None:
            print(f"[{ocioso_desde}ms - {t}ms] CPU ociosa (todos os processos bloqueados)")
            ocioso_desde = None
        despachar(p)
        inicio = t
        usado = 0
        eventos = []
        while True:
            executar_passo(p, False, [])
            usado += 1
            eventos += liberar_bloqueados()
            if p["restante"] == 0:
                concluir(p)
                motivo = f"PID {p['pid']} CONCLUÍDO!"
                break
            if len(checar_syscall(p)) > 0:
                motivo = f"Dispara Syscall -> Estado BLOQUEADO (até t={p['desbloqueio']}ms)"
                break
            outro = mais_prioritario_pronto(p)
            if outro is not None:
                ficar_pronto(p)
                motivo = (f"Preemptado pelo PID {outro['pid']} (prioridade maior) "
                          f"-> Volta p/ Fila P{p['prioridade']}")
                break
            if usado == quantum:
                ficar_pronto(p, True)
                motivo = f"Quantum {quantum}ms expirou -> Volta p/ Fila P{p['prioridade']}"
                break
        print(f"[{inicio}ms - {t}ms] Executando PID {p['pid']} | {motivo}")
        for linha in eventos:
            print(linha)
    print()
    linhas = []
    for i in range(mem.NUM_MOLDURAS):
        if mem.molduras[i] is not None:
            nome, pagina = mem.molduras[i]
            ultimo = mem.processos[nome]["tabela"][pagina]["tempo"]
            linhas.append((i, f"PID {mem.processos[nome]['pid']} / P{pagina}", "RESIDENTE", ultimo))
    tabela_ram(linhas)
    print()
    mostrar_metricas()


# ---------- métricas ----------
def mostrar_metricas():
    concluidos = []
    for p in procs:
        if p["estado"] == "CONCLUÍDO":
            concluidos.append(p)
    if len(concluidos) == 0:
        print("Nenhum processo concluído ainda.")
        return
    borda = "+----------+------------+---------------+-------------------+------------+---------------------+"
    print("================ METRICAS FINAIS DO ESCALONADOR ================")
    print(borda)
    print("| Processo | Prioridade | Tempo Chegada | Tempo Espera (WT) | Bloqueado  | Turnaround Time(TAT)|")
    print(borda)
    soma_wt = 0
    soma_tat = 0
    for p in sorted(concluidos, key=chave_fim):
        tat = p["fim"] - p["chegada"]
        soma_wt += p["espera"]
        soma_tat += tat
        print(f"| PID {p['pid']:<4} | {p['prioridade']:^10} | {str(p['chegada']) + ' ms':^13} | "
              f"{str(p['espera']) + ' ms':^17} | {str(p['bloqueado']) + ' ms':^10} | {str(tat) + ' ms':^19} |")
    print(borda)
    print()
    print(f"* Tempo Médio de Espera (AWT)  : {soma_wt / len(concluidos):.2f} ms")
    print(f"* Tempo Médio de Retorno (ATT) : {soma_tat / len(concluidos):.2f} ms")
    print(f"* Trocas de Contexto Totais    : {trocas} trocas")
    print(f"* Utilização Global da CPU     : {ocupado * 100 // t}%")
    print(f"* Page Faults / Substituições  : {mem.page_faults} / {mem.substituicoes}")
    print()
    print("========================================================================")


def mostrar_processos():
    print("[TABELA DE PROCESSOS]")
    for p in procs:
        linha = (f"PID {p['pid']} {p['nome']:<14} prioridade={p['prioridade']} {p['tipo']:<8} "
                 f"estado={p['estado']:<10} restante={p['restante']}ms")
        print(linha)
        for nome in p["threads"]:
            print(f"      thread {nome}: {p['threads'][nome]}")


# ---------- demonstração ----------
if __name__ == "__main__":
    random.seed(3)
    iniciar("indexada", "root123")
    seg.login("root", "root123")
    seg.criar_grupo("devs")
    seg.criar_usuario("carlos", "carlos123", "devs")

    print("\n=== Exemplo 5.1: criação de processos com perfil de I/O ===")
    print('> create_process --name App_Web --burst 8ms --priority 1 --syscall "read_disk at 3ms (duration: 4ms)"')
    create_process("App_Web", 8, 1, "normal", "read_disk at 3ms (duration: 4ms)", [2, 7, 4, 2, 7, 1, 3, 5])
    print('\n> create_process --name App_Render --burst 5ms --priority 2 --syscall "random"')
    create_process("App_Render", 5, 2, "normal", "random", [0, 1, 2, 3, 4])
    print("\n> create_process --name App_Calc --burst 4ms --priority 2")
    create_process("App_Calc", 4, 2, "normal", None, [0, 1, 2, 3])
    print("\n> create_process --name App_Jogo --burst 6ms --priority 2")
    create_process("App_Jogo", 6, 2, "normal", None, [0, 1, 2, 3, 4, 5])
    print("\n> create_process --name Kernel_Monitor --burst 1ms --priority 1 --type critical")
    create_process("Kernel_Monitor", 1, 1, "critical")
    print("\n> usuário comum tentando criar processo crítico")
    seg.logout()
    seg.login("carlos", "carlos123")
    create_process("Kernel_Falso", 2, 1, "critical")
    seg.logout()
    seg.login("root", "root123")

    print("\n=== Exemplo 5.2: execução com referências a páginas ===")
    print("> run_simulation --process App_Web --steps 3")
    run_simulation("App_Web", 3)

    print("\n=== Exemplo 5.3: bloqueio por syscall e por mutex ===")
    create_thread("App_Render", "T1")
    create_thread("App_Render", "T2")
    print()
    run_simulation("App_Render", 1)
    print()
    mutex_lock("App_Render", "T1", "Buffer_Video")
    print()
    run_simulation("App_Render", 1)
    print()
    mutex_lock("App_Render", "T2", "Buffer_Video")
    print()
    mutex_unlock("App_Render", "T1", "Buffer_Video")
    print()
    mostrar_processos()

    print("\n=== Exemplo 5.4: Prioridade + Round-Robin ===")
    print("> schedule --algorithm Priority_RR --quantum 2ms")
    schedule(2)
    print()
    seg.mostrar_log()
