import zipfile
import io
import os
import sys

tb_jar = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("PLATFORM_JAR_PATH", r"C:\thingsboard\lib\thingsboard.jar")
temp_jar = tb_jar + ".tmp"

print("1. Injecting 15-second heartbeat check...")
with zipfile.ZipFile(tb_jar, "r") as zin:
    inner_jar_bytes = zin.read("BOOT-INF/lib/ui-ngx-4.3.1.5.jar")

inner_buf = io.BytesIO()
with zipfile.ZipFile(io.BytesIO(inner_jar_bytes), "r") as inner_zin:
    with zipfile.ZipFile(inner_buf, "w", compression=zipfile.ZIP_DEFLATED) as inner_zout:
        for item in inner_zin.infolist():
            data = inner_zin.read(item.filename)
            if item.filename == "public/index.html":
                html = data.decode("utf-8")
                heartbeat_script = """<script>
(function() {
  function checkLicense() {
    var xhr = new XMLHttpRequest();
    xhr.open('GET', 'http://' + window.location.hostname + ':8085/api/status', true);
    xhr.onload = function() {
      if (xhr.status === 200) {
        var res = JSON.parse(xhr.responseText);
        if (!res.active) {
          window.location.replace('http://' + window.location.hostname + ':8085/activate');
        }
      } else {
        window.location.replace('http://' + window.location.hostname + ':8085/activate');
      }
    };
    xhr.onerror = function() {
      window.location.replace('http://' + window.location.hostname + ':8085/activate');
    };
    xhr.send();
  }
  checkLicense();
  setInterval(checkLicense, 15000);
})();
</script>"""
                # Remove previous redirect script if present and insert new heartbeat
                if "heartbeat" not in html and "8085/api/status" in html:
                    # Clean previous injection from index.html
                    import re
                    html = re.sub(r'<script>\s*\(function\(\)[\s\S]*?8085/api/status[\s\S]*?</script>', '', html)
                
                html = html.replace("<head>", "<head>\n  " + heartbeat_script)
                data = html.encode("utf-8")
            inner_zout.writestr(item, data)

new_inner_bytes = inner_buf.getvalue()

print("2. Repacking jar...")
with zipfile.ZipFile(tb_jar, "r") as zin:
    with zipfile.ZipFile(temp_jar, "w") as zout:
        for item in zin.infolist():
            if item.filename == "BOOT-INF/lib/ui-ngx-4.3.1.5.jar":
                zout.writestr(item, new_inner_bytes, compress_type=zipfile.ZIP_STORED)
            else:
                zout.writestr(item, zin.read(item.filename), compress_type=item.compress_type)

print("3. Applying changes...")
os.replace(temp_jar, tb_jar)
print("\nSUCCESS! Heartbeat check applied. ThingsBoard will now check status every 15 seconds.")