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
import android.util.Base64;
import android.view.InputDevice;
import android.view.MotionEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.InputStreamReader;
import java.io.PrintWriter;
import java.util.ArrayList;
import org.json.JSONArray;
import org.json.JSONObject;

/** API 35 test-only instrumentation. Runs under its own package, has no network permission. */
public final class device_ui extends Instrumentation {
    static final String APP = "cn.campusbites";
    private UiAutomation ui;
    private String channel;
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
                PrintWriter out = new PrintWriter(client.getOutputStream(),true);
                out.println("ready");
                for (String line; (line=in.readLine())!=null;) {
                    if ("close".equals(line)) break;
                    try {
                        Object data = command(new JSONObject(line));
                        out.println(new JSONObject().put("data", data).toString());
                    } catch (Exception failure) {
                        // Do not echo the request, field values or UI tree into logs.
                        out.println(new JSONObject().put("error",failure.getClass().getSimpleName()).toString());
                    }
                }
                code = 0;
            }
        } catch (Exception ignored) {
            code = 2;
        } finally {
            finish(code, new Bundle());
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

    private Object command(JSONObject request) throws Exception {
        String op = request.getString("op");
        AccessibilityNodeInfo root = root();
        if (root == null) {
            if ("nodes".equals(op)) return new JSONArray();
            throw new SecurityException();
        }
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
            if (b == null || root() == null) throw new IllegalStateException();
            ByteArrayOutputStream buffer = new ByteArrayOutputStream();
            if (!b.compress(Bitmap.CompressFormat.PNG,100,buffer)) throw new IllegalStateException();
            b.recycle();
            return Base64.encodeToString(buffer.toByteArray(),Base64.NO_WRAP);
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
