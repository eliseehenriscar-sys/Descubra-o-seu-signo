#!/usr/bin/env python3
"""
Estacionamento - Servidor + SQLite
Roda: python3 app.py
Cria automaticamente: estacionamento.db
"""
import http.server
import socketserver
import os
import sys
import json
import sqlite3
import socket
from urllib.parse import urlparse, parse_qs
from datetime import datetime

PORT_INICIAL = 8000
DB_NAME = "estacionamento.db"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE_DIR)
DB_PATH = os.path.join(BASE_DIR, DB_NAME)


def porta_livre(inicio=8000, tentativas=20):
    for porta in range(inicio, inicio + tentativas):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("", porta))
                return porta
            except OSError:
                continue
    return None


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def criar_banco():
    print(f"[DB] Caminho: {DB_PATH}")
    conn = get_conn()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS vagas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            numero TEXT UNIQUE NOT NULL,
            status TEXT NOT NULL DEFAULT 'livre'
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS registros (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            placa TEXT NOT NULL,
            modelo TEXT,
            vaga TEXT,
            entrada TEXT NOT NULL,
            saida TEXT,
            status TEXT NOT NULL DEFAULT 'dentro'
        )
    """)

    cur.execute("SELECT COUNT(*) FROM vagas")
    if cur.fetchone()[0] == 0:
        for i in range(1, 11):
            cur.execute(
                "INSERT INTO vagas (numero, status) VALUES (?, 'livre')",
                (f"V{i:02d}",)
            )
        conn.commit()
        print("[DB] 10 vagas criadas (V01 a V10).")
    else:
        cur.execute("SELECT COUNT(*) FROM vagas")
        print(f"[DB] Vagas: {cur.fetchone()[0]}")

    cur.execute("SELECT COUNT(*) FROM registros")
    print(f"[DB] Registros: {cur.fetchone()[0]}")
    conn.close()


def listar_vagas():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM vagas ORDER BY numero")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def listar_registros(limite=50):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM registros ORDER BY id DESC LIMIT ?",
        (limite,)
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def entrar_veiculo(placa, modelo, vaga):
    placa = placa.strip().upper()
    modelo = (modelo or "").strip()
    vaga = vaga.strip().upper()
    agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = get_conn()
    cur = conn.cursor()

    cur.execute("SELECT status FROM vagas WHERE numero = ?", (vaga,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return {"ok": False, "erro": "Vaga não existe."}
    if row["status"] != "livre":
        conn.close()
        return {"ok": False, "erro": "Vaga já está ocupada."}

    cur.execute(
        "SELECT id FROM registros WHERE placa = ? AND status = 'dentro'",
        (placa,)
    )
    if cur.fetchone():
        conn.close()
        return {"ok": False, "erro": "Este veículo já está no estacionamento."}

    cur.execute("UPDATE vagas SET status = 'ocupada' WHERE numero = ?", (vaga,))
    cur.execute(
        "INSERT INTO registros (placa, modelo, vaga, entrada, status) VALUES (?, ?, ?, ?, 'dentro')",
        (placa, modelo, vaga, agora)
    )
    conn.commit()
    conn.close()
    return {"ok": True, "mensagem": f"{placa} entrou na vaga {vaga}."}


def sair_veiculo(placa):
    placa = placa.strip().upper()
    agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM registros WHERE placa = ? AND status = 'dentro' ORDER BY id DESC LIMIT 1",
        (placa,)
    )
    reg = cur.fetchone()
    if not reg:
        conn.close()
        return {"ok": False, "erro": "Veículo não encontrado dentro do estacionamento."}

    vaga = reg["vaga"]
    cur.execute(
        "UPDATE registros SET saida = ?, status = 'saiu' WHERE id = ?",
        (agora, reg["id"])
    )
    cur.execute("UPDATE vagas SET status = 'livre' WHERE numero = ?", (vaga,))
    conn.commit()
    conn.close()
    return {"ok": True, "mensagem": f"{placa} saiu da vaga {vaga}."}


def status_banco():
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM vagas")
        total_vagas = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM vagas WHERE status = 'livre'")
        livres = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM registros WHERE status = 'dentro'")
        dentro = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM registros")
        total_reg = cur.fetchone()[0]
        conn.close()
        return {
            "ok": True,
            "caminho": DB_PATH,
            "total_vagas": total_vagas,
            "vagas_livres": livres,
            "veiculos_dentro": dentro,
            "total_registros": total_reg
        }
    except Exception as e:
        return {"ok": False, "erro": str(e)}


class MyHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()

    def log_message(self, format, *args):
        print(f"[{self.log_date_time_string()}] {args[0]}")

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/api/status":
            self._json(status_banco())
            return
        if path == "/api/vagas":
            self._json({"ok": True, "vagas": listar_vagas()})
            return
        if path == "/api/registros":
            self._json({"ok": True, "registros": listar_registros()})
            return
        if path == "/api/entrar":
            placa = (qs.get("placa") or [""])[0]
            modelo = (qs.get("modelo") or [""])[0]
            vaga = (qs.get("vaga") or [""])[0]
            if not placa or not vaga:
                self._json({"ok": False, "erro": "Informe placa e vaga."}, 400)
                return
            self._json(entrar_veiculo(placa, modelo, vaga))
            return
        if path == "/api/sair":
            placa = (qs.get("placa") or [""])[0]
            if not placa:
                self._json({"ok": False, "erro": "Informe a placa."}, 400)
                return
            self._json(sair_veiculo(placa))
            return
        if path == "/" or path == "/index.html":
            self.path = "/index.html"
            return super().do_GET()
        return super().do_GET()

    def _json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print("=" * 50)
    print("  Estacionamento + SQLite")
    print("=" * 50)
    criar_banco()
    st = status_banco()
    print(f"[DB] Vagas: {st.get('total_vagas')} | Livres: {st.get('vagas_livres')}")

    porta = porta_livre(PORT_INICIAL)
    if porta is None:
        print("Nenhuma porta livre. Tente: fuser -k 8000/tcp")
        sys.exit(1)
    if porta != PORT_INICIAL:
        print(f"[AVISO] Porta {PORT_INICIAL} ocupada → usando {porta}")

    try:
        socketserver.TCPServer.allow_reuse_address = True
        with socketserver.TCPServer(("", porta), MyHandler) as httpd:
            print(f"  → http://127.0.0.1:{porta}")
            print(f"  → http://127.0.0.1:{porta}/api/status")
            print("  Ctrl+C para parar")
            print("=" * 50)
            httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor encerrado.")
    except OSError as e:
        print(f"Erro: {e}")
        sys.exit(1)
