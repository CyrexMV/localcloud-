package de.localcloud.agent;

import android.os.Environment;
import android.os.StatFs;
import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.RandomAccessFile;

/**
 * Executes file operations on the Android tablet's storage on behalf of the PC server.
 */
public class FileBridge {

    public static JSONObject handle(String action, JSONObject payload) throws Exception {
        switch (action) {
            case "drives":
                return getDrives();
            case "list":
                return listDir(payload.optString("path", ""), payload.optBoolean("show_hidden", false));
            case "stat":
                return statPath(payload.getString("path"));
            case "read_file":
                return readFileChunk(
                        payload.getString("path"),
                        payload.optLong("offset", 0),
                        payload.optInt("length", 384 * 1024)
                );
            case "write_file":
                return writeFileChunk(
                        payload.getString("path"),
                        payload.optLong("offset", 0),
                        payload.optBoolean("truncate", false),
                        payload.optString("chunk_b64", "")
                );
            case "mkdir":
                return mkdir(
                        payload.getString("path"),
                        payload.getString("name"),
                        payload.optBoolean("exist_ok", false)
                );
            case "rename":
                return rename(payload.getString("path"), payload.getString("new_name"));
            case "delete":
                return deletePaths(payload.getJSONArray("paths"));
            case "copy":
                return transferPaths(payload.getJSONArray("sources"), payload.getString("destination"), false);
            case "move":
                return transferPaths(payload.getJSONArray("sources"), payload.getString("destination"), true);
            case "search":
                return search(
                        payload.optString("path", ""),
                        payload.optString("q", ""),
                        payload.optBoolean("show_hidden", false)
                );
            default:
                throw new IllegalArgumentException("Unbekannte Aktion: " + action);
        }
    }

    private static File getRootDir() {
        return Environment.getExternalStorageDirectory();
    }

    private static JSONObject getDrives() throws Exception {
        File root = getRootDir();
        JSONArray drives = new JSONArray();
        StatFs stat = new StatFs(root.getAbsolutePath());
        long total = stat.getTotalBytes();
        long free = stat.getAvailableBytes();
        long used = Math.max(0, total - free);

        JSONObject internal = new JSONObject();
        internal.put("name", "Interner Speicher");
        internal.put("letter", "Tablet");
        internal.put("path", root.getAbsolutePath());
        internal.put("total", total);
        internal.put("used", used);
        internal.put("free", free);
        drives.put(internal);

        JSONArray quick = new JSONArray();
        addQuick(quick, "Interner Speicher", root, "home");
        addQuick(quick, "Downloads", new File(root, "Download"), "downloads");
        addQuick(quick, "Kamera (DCIM)", new File(root, "DCIM"), "pictures");
        addQuick(quick, "Bilder", new File(root, "Pictures"), "pictures");
        addQuick(quick, "Dokumente", new File(root, "Documents"), "documents");
        addQuick(quick, "Filme", new File(root, "Movies"), "videos");
        addQuick(quick, "Musik", new File(root, "Music"), "music");

        JSONObject res = new JSONObject();
        res.put("drives", drives);
        res.put("quick_access", quick);
        return res;
    }

    private static void addQuick(JSONArray arr, String label, File dir, String icon) throws Exception {
        if (dir.exists() && dir.isDirectory()) {
            JSONObject obj = new JSONObject();
            obj.put("name", label);
            obj.put("path", dir.getAbsolutePath());
            obj.put("icon", icon);
            arr.put(obj);
        }
    }

    private static JSONObject listDir(String rawPath, boolean showHidden) throws Exception {
        File root = getRootDir();
        File target = (rawPath == null || rawPath.trim().isEmpty()) ? root : new File(rawPath);
        if (!target.exists()) throw new IOException("Pfad nicht gefunden: " + target.getAbsolutePath());
        if (!target.isDirectory()) throw new IOException("Kein Ordner: " + target.getAbsolutePath());

        File[] children = target.listFiles();
        JSONArray items = new JSONArray();
        if (children != null) {
            for (File f : children) {
                if (!showHidden && f.getName().startsWith(".")) continue;
                items.put(fileToJson(f, null));
            }
        }

        // Build breadcrumbs relative to storage root
        JSONArray crumbs = new JSONArray();
        String rootPath = root.getAbsolutePath();
        String curPath = target.getAbsolutePath();
        JSONObject rootCrumb = new JSONObject();
        rootCrumb.put("name", "Tablet");
        rootCrumb.put("path", rootPath);
        crumbs.put(rootCrumb);

        if (curPath.startsWith(rootPath) && curPath.length() > rootPath.length()) {
            String rel = curPath.substring(rootPath.length()).replaceAll("^/+", "");
            String acc = rootPath;
            for (String part : rel.split("/")) {
                if (part.isEmpty()) continue;
                acc = acc + "/" + part;
                JSONObject c = new JSONObject();
                c.put("name", part);
                c.put("path", acc);
                crumbs.put(c);
            }
        }

        String parent = null;
        if (!curPath.equals(rootPath) && target.getParentFile() != null) {
            parent = target.getParentFile().getAbsolutePath();
        }

        JSONObject res = new JSONObject();
        res.put("path", curPath);
        res.put("parent", parent != null ? parent : JSONObject.NULL);
        res.put("breadcrumbs", crumbs);
        res.put("items", items);
        return res;
    }

    private static JSONObject statPath(String path) throws Exception {
        File f = new File(path);
        if (!f.exists()) throw new IOException("Datei nicht gefunden");
        return fileToJson(f, null);
    }

    private static JSONObject fileToJson(File f, String relDir) throws Exception {
        JSONObject obj = new JSONObject();
        boolean isDir = f.isDirectory();
        String name = f.getName();
        int dot = name.lastIndexOf('.');
        String ext = (!isDir && dot > 0) ? name.substring(dot + 1).toLowerCase() : "";

        obj.put("name", name);
        obj.put("path", f.getAbsolutePath());
        obj.put("is_dir", isDir);
        obj.put("size", isDir ? 0L : f.length());
        obj.put("mtime", f.lastModified() / 1000.0);
        obj.put("ext", ext);
        if (relDir != null && !relDir.isEmpty()) {
            obj.put("rel_dir", relDir);
        }
        return obj;
    }

    private static JSONObject readFileChunk(String path, long offset, int length) throws Exception {
        File f = new File(path);
        if (!f.exists() || !f.isFile()) throw new IOException("Datei nicht gefunden");
        long totalSize = f.length();
        int toRead = (int) Math.min(length, Math.max(0, totalSize - offset));
        byte[] buf = new byte[toRead];
        int read = 0;
        if (toRead > 0) {
            try (RandomAccessFile raf = new RandomAccessFile(f, "r")) {
                raf.seek(offset);
                while (read < toRead) {
                    int n = raf.read(buf, read, toRead - read);
                    if (n == -1) break;
                    read += n;
                }
            }
        }
        byte[] actual = (read == buf.length) ? buf : java.util.Arrays.copyOf(buf, read);
        JSONObject res = new JSONObject();
        res.put("chunk_b64", Base64.encodeToString(actual, Base64.NO_WRAP));
        res.put("size", totalSize);
        res.put("eof", (offset + read) >= totalSize);
        return res;
    }

    private static JSONObject writeFileChunk(String path, long offset, boolean truncate, String b64) throws Exception {
        File f = new File(path);
        File parent = f.getParentFile();
        if (parent != null && !parent.exists()) parent.mkdirs();

        byte[] data = (b64 == null || b64.isEmpty()) ? new byte[0] : Base64.decode(b64, Base64.DEFAULT);
        try (RandomAccessFile raf = new RandomAccessFile(f, "rw")) {
            if (truncate) raf.setLength(0);
            raf.seek(offset);
            if (data.length > 0) raf.write(data);
        }
        JSONObject res = new JSONObject();
        res.put("ok", true);
        res.put("written", data.length);
        return res;
    }

    private static JSONObject mkdir(String parentPath, String name, boolean existOk) throws Exception {
        if (name == null || name.trim().isEmpty() || name.contains("/") || name.contains("\\")) {
            throw new IllegalArgumentException("Ungültiger Ordnername");
        }
        File dir = new File(parentPath, name.trim());
        if (dir.exists()) {
            if (!existOk) throw new IOException("Ordner existiert bereits");
        } else if (!dir.mkdirs()) {
            throw new IOException("Ordner konnte nicht erstellt werden");
        }
        JSONObject res = new JSONObject();
        res.put("ok", true);
        res.put("path", dir.getAbsolutePath());
        return res;
    }

    private static JSONObject rename(String path, String newName) throws Exception {
        File src = new File(path);
        if (!src.exists()) throw new IOException("Element nicht gefunden");
        File dest = new File(src.getParentFile(), newName.trim());
        if (dest.exists()) throw new IOException("Zielname existiert bereits");
        if (!src.renameTo(dest)) throw new IOException("Umbenennen fehlgeschlagen");
        JSONObject res = new JSONObject();
        res.put("ok", true);
        res.put("path", dest.getAbsolutePath());
        return res;
    }

    private static JSONObject deletePaths(JSONArray paths) throws Exception {
        File root = getRootDir();
        for (int i = 0; i < paths.length(); i++) {
            File target = new File(paths.getString(i));
            if (target.getAbsolutePath().equals(root.getAbsolutePath())) {
                throw new IOException("Hauptspeicher kann nicht gelöscht werden");
            }
            deleteRecursive(target);
        }
        JSONObject res = new JSONObject();
        res.put("ok", true);
        return res;
    }

    private static void deleteRecursive(File f) throws IOException {
        if (!f.exists()) return;
        if (f.isDirectory()) {
            File[] children = f.listFiles();
            if (children != null) {
                for (File c : children) deleteRecursive(c);
            }
        }
        if (!f.delete()) throw new IOException("Löschen fehlgeschlagen: " + f.getName());
    }

    private static JSONObject transferPaths(JSONArray sources, String destDirStr, boolean move) throws Exception {
        File destDir = new File(destDirStr);
        if (!destDir.exists() || !destDir.isDirectory()) throw new IOException("Zielordner nicht gefunden");
        for (int i = 0; i < sources.length(); i++) {
            File src = new File(sources.getString(i));
            if (!src.exists()) continue;
            File dest = uniqueDest(destDir, src.getName());
            if (move && src.renameTo(dest)) continue;
            copyRecursive(src, dest);
            if (move) deleteRecursive(src);
        }
        JSONObject res = new JSONObject();
        res.put("ok", true);
        return res;
    }

    private static File uniqueDest(File dir, String name) {
        File f = new File(dir, name);
        if (!f.exists()) return f;
        int dot = name.lastIndexOf('.');
        String stem = dot > 0 ? name.substring(0, dot) : name;
        String ext = dot > 0 ? name.substring(dot) : "";
        int n = 1;
        while (true) {
            File cand = new File(dir, stem + " (" + n + ")" + ext);
            if (!cand.exists()) return cand;
            n++;
        }
    }

    private static void copyRecursive(File src, File dest) throws IOException {
        if (src.isDirectory()) {
            if (!dest.exists()) dest.mkdirs();
            File[] children = src.listFiles();
            if (children != null) {
                for (File c : children) copyRecursive(c, new File(dest, c.getName()));
            }
        } else {
            byte[] buf = new byte[128 * 1024];
            try (FileInputStream in = new FileInputStream(src); FileOutputStream out = new FileOutputStream(dest)) {
                int n;
                while ((n = in.read(buf)) != -1) out.write(buf, 0, n);
            }
        }
    }

    private static JSONObject search(String rawPath, String q, boolean showHidden) throws Exception {
        File root = (rawPath == null || rawPath.isEmpty()) ? getRootDir() : new File(rawPath);
        String query = q.trim().toLowerCase();
        JSONArray results = new JSONArray();
        boolean[] truncated = new boolean[]{false};
        if (!query.isEmpty() && root.exists()) {
            walkSearch(root, root, query, showHidden, 0, results, truncated);
        }
        JSONObject res = new JSONObject();
        res.put("items", results);
        res.put("truncated", truncated[0]);
        return res;
    }

    private static void walkSearch(File base, File cur, String query, boolean showHidden, int depth, JSONArray out, boolean[] truncated) throws Exception {
        if (depth > 8 || out.length() >= 200) {
            if (out.length() >= 200) truncated[0] = true;
            return;
        }
        File[] children = cur.listFiles();
        if (children == null) return;
        for (File f : children) {
            if (out.length() >= 200) {
                truncated[0] = true;
                return;
            }
            if (!showHidden && f.getName().startsWith(".")) continue;
            if (f.getName().toLowerCase().contains(query)) {
                String rel = cur.getAbsolutePath().equals(base.getAbsolutePath())
                        ? ""
                        : cur.getAbsolutePath().substring(base.getAbsolutePath().length()).replaceAll("^/+", "");
                out.put(fileToJson(f, rel));
            }
            if (f.isDirectory()) {
                walkSearch(base, f, query, showHidden, depth + 1, out, truncated);
            }
        }
    }
}
