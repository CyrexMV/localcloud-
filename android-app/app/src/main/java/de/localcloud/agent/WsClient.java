package de.localcloud.agent;

import android.util.Base64;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.EOFException;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;

import javax.net.ssl.SSLSocketFactory;

/**
 * Minimal, dependency-free RFC 6455 WebSocket client supporting large text frames.
 */
public class WsClient {
    public interface Listener {
        void onOpen();
        void onMessage(String text);
        void onClose(String reason);
    }

    private final URI uri;
    private final Listener listener;
    private final SecureRandom random = new SecureRandom();
    private final Object writeLock = new Object();
    private volatile boolean closed = false;
    private Socket socket;
    private OutputStream out;

    public WsClient(String url, Listener listener) {
        this.uri = URI.create(url);
        this.listener = listener;
    }

    public void connectBlocking() {
        try {
            boolean ssl = "wss".equalsIgnoreCase(uri.getScheme());
            String host = uri.getHost();
            int port = uri.getPort() > 0 ? uri.getPort() : (ssl ? 443 : 80);
            String path = uri.getRawPath();
            if (path == null || path.isEmpty()) path = "/";
            if (uri.getRawQuery() != null) path += "?" + uri.getRawQuery();

            if (ssl) {
                socket = SSLSocketFactory.getDefault().createSocket();
            } else {
                socket = new Socket();
            }
            socket.connect(new InetSocketAddress(host, port), 8000);
            socket.setSoTimeout(0);
            socket.setTcpNoDelay(true);

            out = socket.getOutputStream();
            BufferedInputStream in = new BufferedInputStream(socket.getInputStream(), 65536);

            byte[] keyBytes = new byte[16];
            random.nextBytes(keyBytes);
            String wsKey = Base64.encodeToString(keyBytes, Base64.NO_WRAP);

            String hostHeader = (port == 80 || port == 443) ? host : (host + ":" + port);
            String req = "GET " + path + " HTTP/1.1\r\n"
                    + "Host: " + hostHeader + "\r\n"
                    + "Upgrade: websocket\r\n"
                    + "Connection: Upgrade\r\n"
                    + "Sec-WebSocket-Key: " + wsKey + "\r\n"
                    + "Sec-WebSocket-Version: 13\r\n\r\n";
            out.write(req.getBytes(StandardCharsets.UTF_8));
            out.flush();

            String statusLine = readHeaderLine(in);
            if (statusLine == null || !statusLine.contains("101")) {
                throw new IOException("Handshake fehlgeschlagen: " + statusLine);
            }
            while (true) {
                String line = readHeaderLine(in);
                if (line == null || line.isEmpty()) break;
            }

            listener.onOpen();
            readLoop(in);
        } catch (Exception e) {
            if (!closed) {
                listener.onClose(e.getMessage() != null ? e.getMessage() : "Verbindung getrennt");
            }
        } finally {
            closeQuietly();
        }
    }

    private String readHeaderLine(InputStream in) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        int prev = -1;
        while (true) {
            int b = in.read();
            if (b == -1) return null;
            if (prev == '\r' && b == '\n') {
                byte[] arr = baos.toByteArray();
                return new String(arr, 0, Math.max(0, arr.length - 1), StandardCharsets.UTF_8);
            }
            baos.write(b);
            prev = b;
        }
    }

    private void readLoop(InputStream in) throws IOException {
        ByteArrayOutputStream fragBuf = new ByteArrayOutputStream();
        while (!closed) {
            int b0 = in.read();
            if (b0 == -1) break;
            int b1 = in.read();
            if (b1 == -1) break;

            boolean fin = (b0 & 0x80) != 0;
            int opcode = b0 & 0x0F;
            boolean masked = (b1 & 0x80) != 0;
            long len = b1 & 0x7F;

            if (len == 126) {
                len = ((in.read() & 0xFF) << 8) | (in.read() & 0xFF);
            } else if (len == 127) {
                len = 0;
                for (int i = 0; i < 8; i++) {
                    len = (len << 8) | (in.read() & 0xFF);
                }
            }

            byte[] mask = null;
            if (masked) {
                mask = new byte[4];
                readFully(in, mask);
            }

            if (len > 32L * 1024L * 1024L) {
                throw new IOException("Frame zu groß");
            }
            byte[] payload = new byte[(int) len];
            if (len > 0) {
                readFully(in, payload);
                if (mask != null) {
                    for (int i = 0; i < payload.length; i++) {
                        payload[i] ^= mask[i & 3];
                    }
                }
            }

            if (opcode == 0x8) { // Close
                break;
            } else if (opcode == 0x9) { // Ping -> Pong
                sendFrame(0xA, payload);
            } else if (opcode == 0xA) { // Pong
                // ignore
            } else if (opcode == 0x1 || opcode == 0x0) {
                fragBuf.write(payload);
                if (fin) {
                    String msg = new String(fragBuf.toByteArray(), StandardCharsets.UTF_8);
                    fragBuf.reset();
                    listener.onMessage(msg);
                }
            }
        }
        if (!closed) {
            listener.onClose("Server getrennt");
        }
    }

    private void readFully(InputStream in, byte[] buf) throws IOException {
        int off = 0;
        while (off < buf.length) {
            int n = in.read(buf, off, buf.length - off);
            if (n == -1) throw new EOFException("Stream beendet");
            off += n;
        }
    }

    public void sendText(String text) throws IOException {
        sendFrame(0x1, text.getBytes(StandardCharsets.UTF_8));
    }

    private void sendFrame(int opcode, byte[] payload) throws IOException {
        synchronized (writeLock) {
            if (closed || out == null) throw new IOException("Socket geschlossen");
            ByteArrayOutputStream header = new ByteArrayOutputStream(14);
            header.write(0x80 | (opcode & 0x0F));
            int len = payload.length;
            if (len <= 125) {
                header.write(0x80 | len);
            } else if (len <= 65535) {
                header.write(0x80 | 126);
                header.write((len >>> 8) & 0xFF);
                header.write(len & 0xFF);
            } else {
                header.write(0x80 | 127);
                long l = len;
                for (int i = 7; i >= 0; i--) {
                    header.write((int) ((l >>> (8 * i)) & 0xFF));
                }
            }
            byte[] mask = new byte[4];
            random.nextBytes(mask);
            header.write(mask);

            byte[] masked = new byte[len];
            for (int i = 0; i < len; i++) {
                masked[i] = (byte) (payload[i] ^ mask[i & 3]);
            }
            out.write(header.toByteArray());
            out.write(masked);
            out.flush();
        }
    }

    public void close() {
        closed = true;
        closeQuietly();
    }

    private void closeQuietly() {
        try {
            if (socket != null) socket.close();
        } catch (Exception ignored) {
        }
    }
}
