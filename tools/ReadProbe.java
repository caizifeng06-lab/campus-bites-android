import java.io.*;
import java.net.*;
import java.security.*;
import java.security.cert.CertificateFactory;
import javax.net.ssl.*;
import org.json.*;

/** Read-only Android transport witness, run on fresh AVDs before the APK transition. */
public final class ReadProbe {
    static SSLSocketFactory tls;
    static String root;
    static byte[] get(String path, int expected) throws Exception {
        if (!path.startsWith("/") || path.startsWith("//")) throw new IOException("bad path");
        HttpsURLConnection c = (HttpsURLConnection)new URL(root+path).openConnection(Proxy.NO_PROXY);
        c.setSSLSocketFactory(tls);
        c.setUseCaches(false);
        c.setInstanceFollowRedirects(false);
        c.setConnectTimeout(12000);
        c.setReadTimeout(12000);
        int status = c.getResponseCode();
        if (status != expected || !"no-store".equals(c.getHeaderField("Cache-Control")))
            throw new IOException(path+" status "+status+" expected "+expected);
        ByteArrayOutputStream body = new ByteArrayOutputStream();
        try (InputStream in = status==200 ? c.getInputStream() : c.getErrorStream()) {
            byte[] buffer = new byte[4096];
            for (int n; (n=in.read(buffer))!=-1;) body.write(buffer,0,n);
        } finally { c.disconnect(); }
        return body.toByteArray();
    }
    static JSONObject data(String path) throws Exception {
        return new JSONObject(new String(get(path,200),"UTF-8"));
    }
    static JSONObject find(JSONObject page, String id) throws Exception {
        JSONArray rows = page.getJSONArray("items");
        for (int i=0;i<rows.length();i++)
            if (id.equals(rows.getJSONObject(i).getString("id"))) return rows.getJSONObject(i);
        throw new IOException("missing offer "+id);
    }
    public static void main(String[] a) throws Exception {
        root = "https://127.0.0.1:"+Integer.parseInt(a[0]);
        KeyStore ks = KeyStore.getInstance(KeyStore.getDefaultType());
        ks.load(null);
        try (InputStream file = new FileInputStream("/data/local/tmp/cb050.crt")) {
            ks.setCertificateEntry("lab",CertificateFactory.getInstance("X.509").generateCertificate(file));
        }
        TrustManagerFactory tm = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
        tm.init(ks);
        SSLContext ctx = SSLContext.getInstance("TLS");
        ctx.init(null,tm.getTrustManagers(),null);
        tls = ctx.getSocketFactory();
        String id = a[1], query = "?campus="+URLEncoder.encode("粤海","UTF-8")+
            "&day=2026-12-21&period="+URLEncoder.encode("午餐","UTF-8");
        JSONObject boot = data("/v2/bootstrap?campus="+URLEncoder.encode("粤海","UTF-8"));
        JSONObject page = data("/v1/menus"+query+"&q=CB050&limit=100&kind="+URLEncoder.encode("校内","UTF-8"));
        JSONObject cat = data("/v1/catalog"+query);
        JSONObject detail = data("/v2/offers/"+id+query);
        JSONObject compare = data("/v2/compare"+query+"&left="+id+"&right="+a[2]);
        JSONObject item=detail.getJSONObject("item");
        for (JSONObject src: new JSONObject[]{page,cat,compare,detail})
            for (String k: new String[]{"config_version","catalog_version","media_version"})
                if (boot.getLong(k)!=src.getLong(k)) throw new IOException(k+" divergence");
        for (JSONObject src: new JSONObject[]{page,cat,compare})
            if (!find(src,id).toString().equals(item.toString())) throw new IOException("read divergence");
        if (!item.isNull("media")) {
            JSONObject media = item.getJSONObject("media");
            byte[] bytes = get(media.getString("url"),200);
            StringBuilder hash=new StringBuilder();
            for (byte b:MessageDigest.getInstance("SHA-256").digest(bytes)) hash.append(String.format("%02x",b&255));
            if (!hash.toString().equals(media.getString("sha256"))) throw new IOException("media corruption");
            android.graphics.Bitmap bitmap = android.graphics.BitmapFactory.decodeByteArray(bytes,0,bytes.length);
            if (bitmap==null || bitmap.getWidth()!=media.getInt("width") || bitmap.getHeight()!=media.getInt("height"))
                throw new IOException("image dimensions");
            bitmap.recycle();
        }
        if (!a[3].equals("-")) get(a[3],404);
        if (!a[4].equals("-")) get("/v1/menus"+query+"&q=CB050&kind="+URLEncoder.encode("校内","UTF-8")+
                                  "&offset=100&version="+a[4],409);
        JSONObject result = new JSONObject().put("item",item).put("page",page.getString("version"));
        for (String k: new String[]{"config_version","catalog_version","media_version","budgets","announcement"})
            result.put(k,boot.get(k));
        System.out.println(result);
    }
}
