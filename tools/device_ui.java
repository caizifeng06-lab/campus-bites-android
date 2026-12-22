package school.cb050.uiprobe;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.AccessibilityServiceInfo;
import android.app.Instrumentation;
import android.app.UiAutomation;
import android.graphics.Bitmap;
import android.graphics.Rect;
import android.net.LocalServerSocket;
import android.net.LocalSocket;
import android.os.Bundle;
import android.os.SystemClock;
import java.util.zip.CRC32;
import android.view.InputDevice;
import android.view.MotionEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.util.ArrayList;
import org.json.JSONArray;
import org.json.JSONObject;

/** API 35 test-only instrumentation. Runs under its own package, has no network permission. */
public final class device_ui extends Instrumentation {
    static final String APP = "cn.campusbites";
    private UiAutomation ui;
    private String channel;
    private boolean reading;
    private int priorFlags;
    private AccessibilityNodeInfo readTarget;
    private String readLabel;
    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        channel = arguments.getString("channel");
        start();
    }
    @Override public void onStart() {
        int code = 1;
        try (LocalServerSocket server = new LocalServerSocket(channel)) {
            ui = getUiAutomation(UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES);
            AccessibilityServiceInfo settings = ui.getServiceInfo();
            settings.flags |= AccessibilityServiceInfo.FLAG_REPORT_VIEW_IDS
                           | AccessibilityServiceInfo.FLAG_INCLUDE_NOT_IMPORTANT_VIEWS;
            ui.setServiceInfo(settings);
            try (LocalSocket client = server.accept()) {
                int peer = client.getPeerCredentials().getUid();
                if (peer != 0 && peer != 2000) throw new SecurityException();
                client.setSoTimeout(300000);
                BufferedReader in = new BufferedReader(new InputStreamReader(client.getInputStream(), "UTF-8"));
                OutputStream out = client.getOutputStream();
                out.write("ready\n".getBytes("UTF-8"));
                out.flush();
                for (String line; (line=in.readLine())!=null;) {
                    if ("close".equals(line)) break;
                    JSONObject header = new JSONObject();
                    byte[] png = null;
                    try {
                        Object data = command(new JSONObject(line));
                        if (data instanceof byte[]) {
                            png = (byte[]) data;
                            CRC32 crc = new CRC32();
                            crc.update(png);
                            header.put("pngBytes",png.length).put("crc32",crc.getValue());
                        } else {
                            header.put("data",data);
                        }
                    } catch (Exception failure) {
                        // Do not echo the request, field values or UI tree into logs.
                        png = null;
                        header = new JSONObject().put("error",failure.getClass().getSimpleName());
                    }
                    // Fail closed on I/O errors. Never append an error to a partial image.
                    out.write((header.toString()+"\n").getBytes("UTF-8"));
                    if (png != null) {
                        for (int i=0; i<png.length; i+=16384)
                            out.write(png,i,Math.min(16384,png.length-i));
                    }
                    out.flush();
                }
                code = 0;
            }
        } catch (Exception ignored) {
            code = 2;
        } finally {
            try { if (reading) readingMode(false); }
            finally { finish(code, new Bundle()); }
        }
    }

    private static String str(CharSequence text) {return text == null ? "" : text.toString();}
    private void walk(AccessibilityNodeInfo node, JSONArray result, ArrayList<AccessibilityNodeInfo> fields,
                      int parent, int depth, boolean masked) throws Exception {
        if (node == null || !APP.contentEquals(str(node.getPackageName())) || depth > 100) return;
        Rect r = new Rect();
        node.getBoundsInScreen(r);
        boolean password = masked || node.isPassword();
        if (node.isVisibleToUser() && !r.isEmpty()) {
            int id = result.length();
            JSONObject n = new JSONObject();
            n.put("package", APP);
            n.put("parent", parent);
            n.put("index",id);
            n.put("text", password ? "" : str(node.getText()));
            n.put("content-desc", password ? "" : str(node.getContentDescription()));
            n.put("hint", str(node.getHintText()));
            n.put("class", str(node.getClassName()));
            n.put("resource-id",str(node.getViewIdResourceName()));
            n.put("bounds",r.toShortString());
            n.put("clickable",Boolean.toString(node.isClickable()));
            n.put("enabled",Boolean.toString(node.isEnabled()));
            n.put("password",Boolean.toString(password));
            n.put("editable",Boolean.toString(node.isEditable()));
            n.put("focused",Boolean.toString(node.isFocused()));
            n.put("focusable",Boolean.toString(node.isFocusable()));
            n.put("selected",Boolean.toString(node.isSelected()));
            n.put("checked",Boolean.toString(node.isChecked()));
            n.put("scrollable",Boolean.toString(node.isScrollable()));
            result.put(n);
            if (node.isEditable()) fields.add(node);
            parent = id;
        }
        for (int i=0;i<node.getChildCount();i++)
            walk(node.getChild(i),result,fields,parent,depth+1,password);
    }

    private void event(long start, int action, int x, int y) {
        MotionEvent e = MotionEvent.obtain(start,SystemClock.uptimeMillis(),action,x,y,0);
        e.setSource(InputDevice.SOURCE_TOUCHSCREEN);
        try {
            if (!ui.injectInputEvent(e, true)) throw new IllegalStateException();
        } finally { e.recycle(); }
    }

    private AccessibilityNodeInfo root() {
        ui.clearCache();
        AccessibilityNodeInfo n = ui.getRootInActiveWindow();
        return n != null && APP.equals(str(n.getPackageName())) ? n : null;
    }

    private boolean focus(AccessibilityNodeInfo n, String text) {
        if(n==null)return false;
        if(text.equals(str(n.getText())) || text.equals(str(n.getContentDescription()))){
            for(AccessibilityNodeInfo target=n;target!=null;target=target.getParent()){
                if(!target.performAction(AccessibilityNodeInfo.ACTION_ACCESSIBILITY_FOCUS))continue;
                SystemClock.sleep(80);
                target.refresh();
                if(target.isAccessibilityFocused())return true;
            }
            return false;
        }
        for(int i=0;i<n.getChildCount();i++) if(focus(n.getChild(i),text))return true;
        return false;
    }

    // Temporary flags belong to this UiAutomation connection only. Keep them
    // stable across the whole inspection and restore even on a lost client.
    private boolean readingMode(boolean enable) {
        if (reading == enable) return !enable;
        AccessibilityServiceInfo settings = ui.getServiceInfo();
        if (enable) {
            priorFlags = settings.flags;
            settings.flags |= AccessibilityServiceInfo.FLAG_REQUEST_TOUCH_EXPLORATION_MODE;
            reading = true;
        } else {
            settings.flags = priorFlags;
            readTarget = null;
            readLabel = null;
        }
        ui.setServiceInfo(settings);
        SystemClock.sleep(250);
        reading = enable;
        return true;
    }

    private AccessibilityNodeInfo readable(AccessibilityNodeInfo n, String label, int depth) {
        if (n == null || depth > 100 || !APP.equals(str(n.getPackageName())) ||
                n.isPassword() || n.isEditable()) return null;
        if (n.isVisibleToUser() && (label.equals(str(n.getText())) ||
                label.equals(str(n.getContentDescription())))) return n;
        for (int i=0; i<n.getChildCount(); i++) {
            AccessibilityNodeInfo hit = readable(n.getChild(i), label, depth+1);
            if (hit != null) return hit;
        }
        return null;
    }

    private static boolean hasClick(AccessibilityNodeInfo n) {
        return n.getActionList().contains(AccessibilityNodeInfo.AccessibilityAction.ACTION_CLICK);
    }

    private AccessibilityNodeInfo owner(AccessibilityNodeInfo label, boolean button) {
        // Never let an unrelated focusable ancestor stand in for readable text.
        if (!button) return label;
        for (AccessibilityNodeInfo n=label; n!=null; n=n.getParent()) {
            if (!APP.equals(str(n.getPackageName())) || n.isPassword() || n.isEditable()) break;
            if (n.isClickable()) return n.isEnabled() && n.isVisibleToUser() && hasClick(n) ? n : null;
        }
        return null;
    }

    private JSONObject readFocus(AccessibilityNodeInfo root, String label, boolean button) throws Exception {
        JSONObject failed = new JSONObject().put("focused",false);
        if (!reading || label.isEmpty()) return failed;
        AccessibilityNodeInfo previous = readTarget;
        readLabel = null;
        readTarget = null;
        AccessibilityNodeInfo target = owner(readable(root,label,0),button);
        if (target == null || target.equals(previous)) return failed;
        if (target.isAccessibilityFocused() &&
                !target.performAction(AccessibilityNodeInfo.ACTION_CLEAR_ACCESSIBILITY_FOCUS)) return failed;
        if (!target.performAction(AccessibilityNodeInfo.ACTION_ACCESSIBILITY_FOCUS)) return failed;
        for (int i=0; i<10; i++) {
            SystemClock.sleep(50);
            if (target.refresh() && target.isAccessibilityFocused()) break;
        }
        // Re-read the accessibility provider after the action. A successful
        // action return alone does not show where the accessibility focus went.
        AccessibilityNodeInfo text = readable(root(),label,0);
        AccessibilityNodeInfo now = owner(text,button);
        if (!target.equals(now) || !now.isAccessibilityFocused() ||
                (previous != null && previous.refresh() && previous.isAccessibilityFocused())) return failed;
        readTarget = now;
        readLabel = button ? label : null;
        Rect bounds = new Rect();
        now.getBoundsInScreen(bounds);
        return new JSONObject().put("focused",true).put("label",label)
                .put("source",label.equals(str(text.getText())) ? "text" : "content-desc")
                .put("owner",text.equals(now) ? "self" : "parent")
                .put("enabled",now.isEnabled()).put("important",now.isImportantForAccessibility())
                .put("clickable",now.isClickable()).put("action",hasClick(now))
                .put("bounds",bounds.toShortString());
    }

    private boolean readClick(AccessibilityNodeInfo root, String label) {
        if (!reading || !label.equals(readLabel) ||
                !("就吃这个".equals(label) || "取消选定".equals(label))) return false;
        readLabel = null;
        AccessibilityNodeInfo target = owner(readable(root,label,0),true);
        return target != null && target.equals(readTarget) && target.isAccessibilityFocused() &&
                target.performAction(AccessibilityNodeInfo.ACTION_CLICK);
    }

    private Object command(JSONObject request) throws Exception {
        String op = request.getString("op");
        if ("reading".equals(op) && !request.getBoolean("enabled")) return readingMode(false);
        AccessibilityNodeInfo root = root();
        if (root == null) {
            if ("nodes".equals(op)) return new JSONArray();
            throw new SecurityException();
        }
        if ("reading".equals(op)) return readingMode(true);
        if ("readFocus".equals(op)) return readFocus(root,request.getString("label"),request.getBoolean("button"));
        if ("readClick".equals(op)) return readClick(root,request.getString("label"));
        if (reading && !"nodes".equals(op) && !"shot".equals(op)) throw new SecurityException();
        if ("focus".equals(op)) {
            AccessibilityServiceInfo settings=ui.getServiceInfo();
            int saved=settings.flags;
            settings.flags|=AccessibilityServiceInfo.FLAG_REQUEST_TOUCH_EXPLORATION_MODE;
            ui.setServiceInfo(settings);
            SystemClock.sleep(250);
            try{return focus(root(),request.getString("label"));}
            finally {
                settings.flags=saved;
                ui.setServiceInfo(settings);
                SystemClock.sleep(250);
            }
        }
        if ("nodes".equals(op) || "field".equals(op)) {
            JSONArray tree = new JSONArray();
            ArrayList<AccessibilityNodeInfo> fields = new ArrayList<>();
            walk(root,tree,fields,-1,0,false);
            if ("nodes".equals(op)) return tree;
            Bundle args = new Bundle();
            args.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,
                                 request.getString("value"));
            return fields.get(request.getInt("index")).performAction(AccessibilityNodeInfo.ACTION_SET_TEXT,args);
        }
        if ("shot".equals(op)) {
            Bitmap b = ui.takeScreenshot();
            if (b == null) throw new IllegalStateException();
            try {
                if (root() == null) throw new IllegalStateException();
                ByteArrayOutputStream buffer = new ByteArrayOutputStream();
                if (!b.compress(Bitmap.CompressFormat.PNG,100,buffer)) throw new IllegalStateException();
                return buffer.toByteArray();
            } finally {
                b.recycle();
            }
        }
        if ("back".equals(op)) return ui.performGlobalAction(AccessibilityService.GLOBAL_ACTION_BACK);
        if ("gesture".equals(op)) {
            int x=request.getInt("x"), y=request.getInt("y"), endX=request.getInt("endX"), endY=request.getInt("endY");
            int steps = request.getInt("steps");
            long start = SystemClock.uptimeMillis();
            event(start,MotionEvent.ACTION_DOWN,x,y);
            for(int i=1;i<=steps;i++){
                SystemClock.sleep(12);
                event(start,MotionEvent.ACTION_MOVE,x+(endX-x)*i/steps,y+(endY-y)*i/steps);
            }
            SystemClock.sleep(18);
            event(start,MotionEvent.ACTION_UP,endX,endY);
            return true;
        }
        throw new IllegalArgumentException();
    }
}
