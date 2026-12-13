import json
import socket
import threading

HOST = '0.0.0.0'
PORT = 50007

clients = []
clients_lock = threading.Lock()

# Wire format: one JSON object per line ("\n"-delimited). The server is a dumb relay:
# every valid line from one client is forwarded to all the others.


def broadcast(sender, line):
    with clients_lock:
        targets = [c for c in clients if c is not sender]
    for c in targets:
        try:
            c.sendall(line)
        except OSError:
            pass


def handle_client(conn, addr):
    print(f"Client connected: {addr}")
    buffer = b''
    try:
        while True:
            data = conn.recv(4096)
            if not data:
                break
            buffer += data
            while b'\n' in buffer:
                line, buffer = buffer.split(b'\n', 1)
                if not line.strip():
                    continue
                try:
                    json.loads(line)
                except ValueError:
                    continue
                broadcast(conn, line + b'\n')
    except OSError:
        pass
    finally:
        with clients_lock:
            if conn in clients:
                clients.remove(conn)
        conn.close()
        print(f"Client disconnected: {addr}")


def main():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((HOST, PORT))
    s.listen()
    print(f"Server listening on {HOST}:{PORT}")
    while True:
        conn, addr = s.accept()
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        with clients_lock:
            clients.append(conn)
        threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\nServer stopped.")
