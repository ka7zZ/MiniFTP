# Configuración de GitHub Copilot

- `copilot-instructions.md`: contexto y reglas globales del proyecto.
- `instructions/`: reglas adicionales según el tipo de archivo.
- `agents/`: seis agentes personalizados para Mentor, Arquitecto, Desarrollador,
  Tester, Revisor y GitHub. Cada agente declara herramientas limitadas a su rol.

Los agentes no fijan modelos ni configuran delegación automática. Solo GitHub
puede preparar commits o publicar, y requiere autorización explícita del alumno.
