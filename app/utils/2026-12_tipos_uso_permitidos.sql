-- Tipos de escenario (tipo de uso) permitidos por materia, separados por coma. Ej: SA06,CS07
-- Se llena desde la página Ocupación de escenarios > Tipo de escenario por materia (archivo SZATUSO).
alter table materias add column if not exists tipos_uso_permitidos text;
