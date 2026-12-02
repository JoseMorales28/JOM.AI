> Copia del documento "Plan de Proyecto - App de IA" (Google Docs) para tenerlo versionado junto al código.

# Plan de Proyecto: Aplicación Integral Guiada por Inteligencia Artificial

## 1. Visión General y Arquitectura Modular
La aplicación está concebida como un ecosistema unificado impulsado por un Núcleo Central de Inteligencia Artificial (Orquestador de IA). En lugar de ofrecer herramientas aisladas, el sistema opera con módulos interconectados que comparten contexto en tiempo real para optimizar la toma de decisiones del usuario y reducir la fatiga cognitiva.

### Módulos Principales del Ecosistema
- **Núcleo Central (Orquestador de IA):** Actúa como el cerebro del sistema. Analiza y cruza constantemente los datos de todos los módulos interconectados para aprender los patrones de conducta del usuario. Realiza ajustes contextuales dinámicos; por ejemplo, si detecta un déficit severo de sueño a través del módulo de salud, ajusta automáticamente la agenda del día priorizando solo las tareas indispensables y sugiriendo la reprogramación de eventos no críticos.
- **Módulo de Vida Diaria:** Gestiona la logística personal de manera proactiva. Incluye la organización de tareas diarias con jerarquización inteligente, un sistema de recordatorios ordenados por prioridad, gestión de eventos personales y de salud, así como la planificación semanal de comidas con generación automática e inteligente del carrito de compras.
- **Módulo de Comunicación:** Diseñado para optimizar la interacción digital. Lee, procesa y filtra correos electrónicos entrantes y mensajes de WhatsApp, clasificándolos por grado de urgencia y redactando borradores de respuesta automáticos contextualizados.
- **Módulo de Bienestar Digital y Salud:** Enfocado en la preservación de la salud física y mental. Gestiona bloques de desconexión digital programada, realiza el monitoreo en segundo plano del tiempo de uso de pantalla y analiza la calidad del rendimiento del sueño tomando como referencia la zona horaria y patrones habituales del usuario.
- **Módulo Financiero y Bursátil:** Administra el presupuesto y los gastos mensuales del usuario, muestra reportes dinámicos parametrizables dentro de la propia app y cuenta con una sección especializada en análisis técnico de activos (criptomonedas y acciones) mediante reconocimiento de patrones de velas japonesas (candlesticks) con alertas contextuales de compra y venta.

## 2. Fase 1: Algoritmos y Lógica (Backend e Inteligencia Artificial)
Esta fase inicial se centra en el desarrollo y validación independiente de los 5 motores lógicos esenciales de la plataforma antes de integrar capas de interfaz visual.

### Motor de Priorización, Agenda y Comidas
- **Jerarquización de Tareas:** Implementación de modelos de ponderación que evalúan urgencia, impacto, fechas de vencimiento y estado energético del usuario para clasificar las pendientes.
- **Gestión de Agenda:** Algoritmo libre de solapamientos para programar citas personales y médicas coordinando restricciones de tiempo preexistentes.
- **Consolidación de Compras:** Transformación automatizada de menús semanales en una lista consolidada de compras, agrupando ingredientes repetidos y optimizando las cantidades requeridas.

### Algoritmo de Salud, Sueño y Desconexión Digital
- **Telemetría de Uso:** Ingesta de datos de la primera y última interacción del día con el dispositivo, sumado al tiempo total de pantalla activa.
- **Normalización Geográfica:** Ajuste de métricas considerando la zona horaria registrada del usuario e indicadores de ritmos circadianos.
- **Modo Desconexión:** Cálculo del índice de descanso y ejecución automática de reglas para bloquear aplicaciones distractoras en períodos de recuperación programados.

### Motor de Finanzas y Reportes en la App
- **Clasificación de Gastos:** Categorización automatizada de transacciones (gastos fijos, variables, recurrentes y extraordinarios).
- **Reportes en la App:** El motor calcula los datos de cada reporte y la sección de Finanzas de la app los muestra directamente (sin generar archivos). El contenido se adapta según la modalidad seleccionada por el usuario:
- **Reporte Ejecutivo:** Resumen conciso de alto nivel con kpis principales.
- **Reporte Detallado:** Desglose exhaustivo por categorías, comercios y fechas.
- **Reporte Comparativo:** Análisis evolutivo respecto a meses o períodos anteriores.

### Algoritmo de Análisis Técnico (Candlesticks)
- **Ingesta de Datos:** Recepción de flujos de datos de mercado en tiempo real (velas OHLCV: Apertura, Máximo, Mínimo, Cierre y Volumen).
- **Reconocimiento de Patrones:** Identificación algorítmica de formaciones de velas japonesas clave (Martillo, Envolvente Alcista/Bajista, Doji, Estrella de la Mañana/Tarde).
- **Confirmación Multi-indicador:** Validación de señales cruzando el patrón detectado con indicadores como RSI (Índice de Fuerza Relativa) y Medias Móviles (EMA/SMA) para emitir alertas de compra (Buy) o venta (Sell).

### Clasificador y Generador de Respuestas (Email y WhatsApp)
- **Filtrado Semántico:** Evaluación del contenido de mensajes para discriminar comunicaciones prioritarias de notificaciones irrelevantes o spam.
- **Borradores Contextuales:** Uso de modelos de lenguaje para generar borradores de respuesta sugeridos adaptados al tono y contexto del remitente.

## 3. Fase 2: Diseño Técnico, Integraciones y Experiencia de Usuario (UX/UI)

### Integraciones y APIs Necesarias
- **WhatsApp:** Integración mediante la WhatsApp Business API, administrando ventanas de atención de 24 horas y plantillas estructuradas previamente aprobadas.
- **Correo Electrónico:** Conexión segura mediante autenticación OAuth2 a través de las APIs oficiales de Gmail y Microsoft Graph, manteniendo soporte para protocolos IMAP/SMTP.
- **Actividad Digital y Salud:** Comunicación con las APIs nativas de telemetría del sistema operativo (Screen Time en iOS y UsageStats en Android) para evaluar métricas de uso y ejecutar restricciones del sistema.
- **Mercados Financieros:** Conexión con proveedores de datos financieros como Binance, CoinGecko, Yahoo Finance o Alpha Vantage para la recepción de feeds de precios en tiempo real.

### Experiencia de Usuario (UX) "Un Solo Toque"
La interfaz está diseñada bajo el principio de fricción mínima. La IA presenta recomendaciones listas para ejecutar mediante una sola confirmación por parte del usuario:
Aprobar y enviar un borrador de correo redactado por la IA.
Confirmar la orden de compra del supermercado con un clic.
Ejecutar una orden financiera o aceptar una alerta de candlestick.
Activar de forma manual el modo de desconexión digital inmediata.

### Sistema Visual (UI Kit)
- **Modo Oscuro Nativo:** Paleta cromática optimizada para entornos con poca luz, reduciendo el cansancio visual y protegiendo la higiene del sueño del usuario.
- **Jerarquía Tipográfica:** Escala tipográfica clara y bien contrastada para facilitar la lectura rápida de datos complejos.
- **Componentes Reutilizables:** Sistema modular de diseño que incluye tarjetas de prioridad, micro-gráficos financieros, componentes de velas japonesas y banners de notificación del sistema.

## 4. Fase 3: Organización de Interfaces (Arquitectura de Pantallas)
La navegación principal se organiza mediante una barra inferior de 4 secciones permanentes, complementada por un centro superior de notificaciones inteligentes.

### Pantalla 1 — Inicio (Panel Inteligente de IA)
Resumen ejecutivo del estado diario en formato de tarjetas apilables.
Puntuación del rendimiento de sueño registrado la noche anterior.
Selección de tareas de máxima prioridad para la jornada actual.
Alertas de inversión activas (oportunidades de compra/venta detectadas).
Botón de acceso rápido para activar el modo de desconexión digital.

### Pantalla 2 — Agenda y Hogar
Estructurada internamente en tres pestañas de fácil acceso:
- **Tareas y Recordatorios:** Listado clasificado dinámicamente por nivel de urgencia e impacto.
- **Calendario:** Vista unificada de compromisos personales, citas de salud y recordatorios clave.
- **Comidas y Carrito:** Planificador del menú semanal e interfaz interactiva de la lista del supermercado.

### Pantalla 3 — Bandeja Unificada
Concentrador de comunicaciones entrantes organizado en dos pestañas: Emails y WhatsApp.
Identificación clara de prioridad mediante etiquetas visuales emitidas por la IA.
Muestra de borradores sugeridos en pantalla con opción de edición rápida y botón de envío inmediato.

### Pantalla 4 — Finanzas e Inversiones
Dividida en dos bloques de análisis operacional:
- **Administración de Gastos:** Control de balance mensual, presupuestos por categoría y una sección de reportes donde se elige y consulta el reporte (Ejecutivo, Detallado o Comparativo) dentro de la app.
- **Análisis de Mercado:** Gráficos interactivos con lectura de candlesticks, panel de configuración de activos en seguimiento (criptomonedas/acciones) e historial detallado de notificaciones operativas.

## 5. Fase 4: Hoja de Ruta y Plan de Desarrollo por Sprints

| Sprint | Enfoque | Entregables | Resultado |
|---|---|---|---|
| Sprint 1 | Cimientos y Vida Diaria | • Configuración de la base de datos unificada.<br>• Módulo de autenticación de usuarios.<br>• Implementación del Núcleo Básico de IA.<br>• Motor de tareas por prioridad y eventos de salud.<br>• Planificador de comidas y generador del carrito. | Aplicación funcional capaz de organizar la rutina diaria y logística personal del usuario. |
| Sprint 2 | Finanzas y Reportes | • Módulo de administración de gastos y presupuesto.<br>• Motor de clasificación de transacciones.<br>• Motor de reportes en la app (datos ya calculados para la pantalla).<br>• Selector de tipo de reporte (Ejecutivo, Detallado, Comparativo). | Sistema de control financiero completo con reportes personalizados consultables en la app. |
| Sprint 3 | Bienestar y Comunicación | • Conexión con APIs de actividad digital (Screen Time / UsageStats).<br>• Algoritmo de análisis de descanso ajustado por región.<br>• Integración con APIs de Gmail y WhatsApp.<br>• Generador de borradores contextuales de respuesta. | Asistente de comunicación y monitor activo de salud digital e higiene del descanso. |
| Sprint 4 | Inversiones y Conexión Total | • Motor de ingesta de datos financieros en tiempo real.<br>• Algoritmo de detección de patrones de candlesticks.<br>• Sistema global de notificaciones push de compra/venta.<br>• Orquestación integral de la IA conectando todos los módulos. | Ecosistema integral operando de forma coordinada e interconectada en tiempo real. |


## 6. Checklist Inicial para Empezar Hoy
- **Definición del Stack Tecnológico:** Seleccionar el lenguaje del backend especializado en lógica de IA/algoritmos (ej. Python con FastAPI/Django), definir la base de datos principal (PostgreSQL/MongoDB) y elegir el framework para el desarrollo móvil/web unificado (ej. Flutter o React Native).
- **Diseño del Esquema de Base de Datos:** Estructurar el modelo de datos relacional/documental que consolide usuarios, configuraciones regionales/zonas horarias, tareas, eventos, listas de compras, transacciones financieras y activos de inversión.
- **Desarrollo y Pruebas Aisladas de Algoritmos:** Programar y validar mediante scripts independientes los motores de la Fase 1 (priorización de tareas, cálculo del índice de sueño y reconocedor de patrones de velas japonesas) utilizando conjuntos de datos de prueba antes de conectarlos a las interfaces.
- **Elaboración de Wireframes Interactivos:** Crear los bocetos y prototipos navegables de las 4 pantallas principales de la aplicación, verificando minuciosamente que cada acción principal respete el principio de diseño de "Un Solo Toque" con el mínimo número de clics posibles.
