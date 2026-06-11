import sensor
import image
import time
import ml
import math
import uos
import gc
import network
import ujson
import pyb
from mqtt import MQTTClient

# ------------------------------------------------------------
# CONFIGURACIÓN
# ------------------------------------------------------------
MIN_CONFIDENCE = 0.55
CONSECUTIVE_REQ = 4
COOLDOWN_MS = 10000
MAX_MISS = 2

VEHICLE_ID = "BUS-042"
WIFI_SSID = "YECLA6"
WIFI_PASS = "WIFI_Yecla0"

MQTT_BROKER = "eu.thingsboard.cloud"
MQTT_PORT = 1883
ACCESS_TOKEN = "ZO3yHPnPr9J0wOqjK8zP"

MQTT_TOPIC_TELEMETRY = "v1/devices/me/telemetry"
MQTT_TOPIC_ATTR = "v1/devices/me/attributes"

# ------------------------------------------------------------
# LEDs
# ------------------------------------------------------------
led_rojo = pyb.LED(1)
led_verde = pyb.LED(2)
led_azul = pyb.LED(3)

for _ in range(3):
    led_verde.on()
    pyb.delay(200)
    led_verde.off()
    pyb.delay(200)

# ------------------------------------------------------------
# CÁMARA
# ------------------------------------------------------------
sensor.reset()
sensor.set_pixformat(sensor.GRAYSCALE)
sensor.set_framesize(sensor.QVGA)
sensor.set_windowing((240, 240))
sensor.skip_frames(time=2000)

# ------------------------------------------------------------
# MODELO
# ------------------------------------------------------------
try:
    net = ml.Model(
        "model/trained.tflite",
        load_to_fb=uos.stat("model/trained.tflite")[6] > (gc.mem_free() - (64 * 1024))
    )
except Exception as e:
    led_rojo.on()
    raise Exception("No se pudo cargar trained.tflite: " + str(e))

try:
    labels = [line.rstrip("\n") for line in open("model/labels.txt")]
except Exception as e:
    led_rojo.on()
    raise Exception("No se pudo cargar labels.txt: " + str(e))

print("Modelo cargado. Clases:", labels)

# ------------------------------------------------------------
# WIFI
# ------------------------------------------------------------
wlan = network.WLAN(network.STA_IF)
wlan.active(True)
wlan.connect(WIFI_SSID, WIFI_PASS)
print("Conectando WiFi...")

led_azul.on()
_wifi_start = time.ticks_ms()
while not wlan.isconnected():
    if time.ticks_diff(time.ticks_ms(), _wifi_start) > 15000:
        print("WiFi no disponible al arranque")
        led_azul.off()
        break
    time.sleep_ms(200)

if wlan.isconnected():
    print("WiFi OK:", wlan.ifconfig()[0])
    led_azul.off()
    led_verde.on()

# ------------------------------------------------------------
# BASE64 LIGERO (no hay módulo nativo en MicroPython)
# ------------------------------------------------------------
_B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"


def b64encode(data):
    result = []
    for i in range(0, len(data), 3):
        chunk = data[i:i+3]
        b = (chunk[0] << 16) | (chunk[1] << 8 if len(chunk) > 1 else 0) | (chunk[2] if len(chunk) > 2 else 0)
        result.append(_B64[(b >> 18) & 0x3F])
        result.append(_B64[(b >> 12) & 0x3F])
        result.append(_B64[(b >> 6) & 0x3F] if len(chunk) > 1 else "=")
        result.append(_B64[b & 0x3F] if len(chunk) > 2 else "=")
    return "".join(result)

# ------------------------------------------------------------
# MQTT
# ------------------------------------------------------------


mqtt_client = None
alert_count = 0


def get_mqtt():
    global mqtt_client
    if mqtt_client is not None:
        return mqtt_client
    if not wlan.isconnected():
        return None
    gc.collect()
    try:
        client = MQTTClient(
            client_id=VEHICLE_ID,
            server=MQTT_BROKER,
            port=MQTT_PORT,
            user=ACCESS_TOKEN,
            password="",
            keepalive=60
        )
        client.connect()
        print("MQTT ThingsBoard OK")
        mqtt_client = client
        return mqtt_client
    except Exception as e:
        print("MQTT no disponible:", e)
        gc.collect()
        return None


def keep_alive():
    global mqtt_client
    if mqtt_client is None:
        return
    try:
        mqtt_client.check_msg()
    except Exception:
        mqtt_client = None
        gc.collect()


def publish_event(cx, cy, score, label, duration_ms):
    global mqtt_client, alert_count
    client = get_mqtt()
    if client is None:
        print("Sin MQTT — evento no enviado")
        return False
    alert_count += 1
    payload = ujson.dumps({
        "vehicle_id": VEHICLE_ID,
        "timestamp_s": time.ticks_ms() // 1000,
        "event": "phone_detected",
        "label": label,
        "confidence": round(score, 2),
        "cx": cx,
        "cy": cy,
        "alert_count": alert_count,
        "duration_ms": duration_ms
    })
    try:
        client.publish(MQTT_TOPIC_TELEMETRY, payload)
        print("Telemetria enviada:", payload)
        return True
    except Exception as e:
        print("Error publish:", e)
        mqtt_client = None
        gc.collect()
        return False


def publish_snapshot(img):
    client = get_mqtt()
    if client is None:
        print("Sin MQTT — snapshot no enviado")
        return
    gc.collect()
    try:
        jpeg = img.compress(quality=25)
        b64 = b64encode(jpeg)
        payload = ujson.dumps({
            "values": {
                "imagen":     "data:image/jpeg;base64," + b64,
                "vehicle_id": VEHICLE_ID
            }
        })
        client.publish(MQTT_TOPIC_TELEMETRY, payload)
        print("Snapshot enviado ({} bytes JPEG)".format(len(jpeg)))
    except Exception as e:
        print("Error snapshot:", e)
        gc.collect()

# ------------------------------------------------------------
# POST-PROCESO FOMO
# ------------------------------------------------------------


threshold_list = [(math.ceil(MIN_CONFIDENCE * 255), 255)]

colors = [
    (255,   0,   0),
    (0, 255,   0),
    (255, 255,   0),
    (0,   0, 255),
    (255,   0, 255),
    (0, 255, 255),
    (255, 255, 255),
]


def fomo_post_process(model, inputs, outputs):
    ob, oh, ow, oc = model.output_shape[0]
    x_scale = inputs[0].roi[2] / ow
    y_scale = inputs[0].roi[3] / oh
    scale = min(x_scale, y_scale)
    x_offset = ((inputs[0].roi[2] - (ow * scale)) / 2) + inputs[0].roi[0]
    y_offset = ((inputs[0].roi[3] - (ow * scale)) / 2) + inputs[0].roi[1]
    ele = [[] for _ in range(oc)]
    for i in range(oc):
        output_slice = outputs[0][0, :, :, i]
        img = image.Image(
            ow, oh, image.GRAYSCALE,
            buffer=bytes([int(min(max(float(v) * 255, 0), 255)) for v in output_slice.flatten()])
        )
        blobs = img.find_blobs(
            threshold_list, x_stride=1, y_stride=1,
            area_threshold=1, pixels_threshold=1
        )
        for b in blobs:
            rect = b.rect()
            x, y, w, h = rect
            score = img.get_statistics(
                thresholds=threshold_list, roi=rect
            ).l_mean() / 255.0
            x = int((x * scale) + x_offset)
            y = int((y * scale) + y_offset)
            w = int(w * scale)
            h = int(h * scale)
            ele[i].append((x, y, w, h, score))
    return ele

# ------------------------------------------------------------
# BUCLE PRINCIPAL
# ------------------------------------------------------------

clock = time.clock()
consecutive_count = 0
miss_count = 0
detection_start = None
last_alert = -COOLDOWN_MS

while True:
    clock.tick()
    img = sensor.snapshot()

    keep_alive()

    phone_this_frame = False
    best_score = 0.0
    best_cx = 0
    best_cy = 0
    best_label = "phone"

    for i, detection_list in enumerate(net.predict([img], callback=fomo_post_process)):
        if i == 0:
            continue
        if not detection_list:
            continue

        for x, y, w, h, score in detection_list:
            cx = math.floor(x + w / 2)
            cy = math.floor(y + h / 2)

            img.draw_circle((cx, cy, 14), color=colors[i], thickness=2)
            img.draw_string(
                cx - 10, cy - 22,
                "{:.0f}%".format(score * 100),
                color=colors[i], scale=1
            )

            if score > best_score:
                phone_this_frame = True
                best_score = score
                best_cx = cx
                best_cy = cy
                best_label = labels[i]

    # --- Filtro temporal con tolerancia ---
    if phone_this_frame:
        if consecutive_count == 0:
            detection_start = time.ticks_ms()
        consecutive_count += 1
        miss_count = 0
    else:
        miss_count += 1
        if miss_count > MAX_MISS:
            consecutive_count = 0
            miss_count = 0
            detection_start = None

    # --- Estado overlay ---
    if consecutive_count >= CONSECUTIVE_REQ:
        estado = "ALERTA: MOVIL"
        color_estado = (255, 0, 0)
    elif consecutive_count > 0:
        estado = "Detectando {}/{}".format(consecutive_count, CONSECUTIVE_REQ)
        color_estado = (255, 255, 0)
    else:
        estado = "OK"
        color_estado = (0, 255, 0)

    wifi_str = "W:OK" if wlan.isconnected() else "W:--"
    mqtt_str = "M:OK" if mqtt_client else "M:--"

    img.draw_string(4,  4, estado,                              color=color_estado,    scale=1)
    img.draw_string(4, 20, "FPS:{:.1f}".format(clock.fps()),   color=(255, 255, 255), scale=1)
    img.draw_string(4, 36, "{} {}".format(wifi_str, mqtt_str), color=(255, 255, 255), scale=1)

    # --- LEDs según estado ---
    if consecutive_count >= CONSECUTIVE_REQ:
        led_rojo.on()
        led_verde.off()
    elif wlan.isconnected():
        led_verde.on()
        led_rojo.off()
    else:
        led_verde.toggle()
        led_rojo.off()

    # --- Serial ---
    if consecutive_count >= CONSECUTIVE_REQ:
        print(">>> ALERTA  score={:.2f}  pos=({},{})".format(best_score, best_cx, best_cy))
    elif phone_this_frame:
        print("Detectando {}/{}  score={:.2f}".format(consecutive_count, CONSECUTIVE_REQ, best_score))
    else:
        print("OK  {:.1f}fps  {}  {}".format(clock.fps(), wifi_str, mqtt_str))

    # --- Disparo MQTT ---
    now = time.ticks_ms()
    if consecutive_count >= CONSECUTIVE_REQ and time.ticks_diff(now, last_alert) >= COOLDOWN_MS:
        duration = time.ticks_diff(now, detection_start) if detection_start else 0
        ok = publish_event(best_cx, best_cy, best_score, best_label, duration)
        publish_snapshot(img)
        last_alert = now
        consecutive_count = 0
        miss_count = 0
        detection_start = None
