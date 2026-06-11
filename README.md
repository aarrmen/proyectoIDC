# proyectoIDC
# Sistema de detección de uso del móvil al volante

## Manual de usuario

Para arrancar el sistema basta con conectar el Portenta a una fuente de alimentación USB. El LED verde parpadeará al arrancar y quedará fijo cuando se conecte al WiFi. El LED rojo se enciende momentáneamente cuando se detecta una alerta. Si el LED rojo queda fijo al arrancar indica un error al cargar el modelo.

### Estados del LED

| LED | Estado | Significado |
|-----|--------|-------------|
| Verde | Parpadea x3 | Sistema arrancando |
| Azul | Fijo | Conectando al WiFi |
| Verde | Fijo | WiFi conectado, sistema operativo |
| Verde | Parpadea | WiFi no disponible |
| Rojo | Fijo al arranque | Error al cargar el modelo |
| Rojo | Fijo en bucle | Alerta activa — móvil detectado |

### Consulta de eventos

Los eventos se consultan accediendo al dashboard en [eu.thingsboard.cloud](https://eu.thingsboard.cloud), donde se puede ver el historial de detecciones filtrado por fecha y hora, el nivel de confianza de cada detección y el contador de alertas acumuladas.

### Solución de problemas

Si el dispositivo deja de enviar datos, basta con desconectar y reconectar la alimentación. El sistema se reconecta automáticamente al WiFi y al broker MQTT al arrancar.

---

## Manual del programador

### Requisitos

- Arduino Portenta H7 con Vision Shield
- OpenMV IDE
- Cuenta en [Edge Impulse](https://edgeimpulse.com)
- Cuenta en [ThingsBoard Cloud](https://eu.thingsboard.cloud)

### Estructura de archivos en el dispositivo

```
/
├── main.py
└── model/
    ├── trained.tflite
    └── labels.txt
```

### Parámetros configurables en main.py

| Parámetro | Valor por defecto | Descripción |
|-----------|-------------------|-------------|
| `MIN_CONFIDENCE` | `0.55` | Umbral mínimo de confianza para considerar una detección válida |
| `CONSECUTIVE_REQ` | `4` | Frames consecutivos con detección necesarios para confirmar alerta |
| `MAX_MISS` | `2` | Frames vacíos tolerados antes de resetear el contador |
| `COOLDOWN_MS` | `10000` | Tiempo mínimo entre alertas en milisegundos |
| `VEHICLE_ID` | `"BUS-042"` | Identificador del vehículo enviado en la telemetría |
| `WIFI_SSID` | `"YECLA6"` | Nombre de la red WiFi |
| `WIFI_PASS` | `"WIFI_Yecla0"` | Contraseña de la red WiFi |
| `ACCESS_TOKEN` | `"ZO3yHPn..."` | Token de acceso del dispositivo en ThingsBoard |

### Entrenar y exportar el modelo

1. Crear un proyecto en Edge Impulse y subir el dataset con dos clases: `phone` y `background`.
2. Configurar el impulso con un bloque de imagen (96×96, escala de grises) y el bloque de aprendizaje FOMO.
3. Entrenar el modelo y exportarlo en formato **TensorFlow Lite (int8)**.
4. Copiar `trained.tflite` y `labels.txt` en la carpeta `model/` del dispositivo.

### Actualizar el código

1. Conectar el Portenta al ordenador mediante USB.
2. Abrir OpenMV IDE.
3. Ir a **Tools → File System**.
4. Copiar el nuevo `main.py` en la raíz del dispositivo.
5. Desconectar el dispositivo — arrancará automáticamente con el nuevo código.

### Telemetría enviada a ThingsBoard

Cada alerta publica dos mensajes MQTT consecutivos en `v1/devices/me/telemetry`:

**Evento:**
```json
{
  "vehicle_id": "BUS-042",
  "timestamp_s": 12345,
  "event": "phone_detected",
  "label": "phone",
  "confidence": 0.87,
  "cx": 120,
  "cy": 115,
  "alert_count": 3,
  "duration_ms": 640
}
```

**Snapshot:**
```json
{
  "values": {
    "imagen": "data:image/jpeg;base64,/9j/4AAQ...",
    "vehicle_id": "BUS-042"
  }
}
```

### Widget de imagen en ThingsBoard

Crear un widget **HTML Card** con los keys `imagen` y `vehicle_id` como fuentes de datos y el siguiente HTML:

```html
<div style="padding:8px">
  <p style="font-size:12px; color:gray;">Última imagen — ${vehicle_id}</p>
  <img
    src="${imagen}"
    style="width:100%; border-radius:8px; object-fit:cover;"
    onerror="this.src='https://via.placeholder.com/400x300?text=Sin+imagen'"
  />
</div>
```
