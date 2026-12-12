"""Fuso de teste em que "agora" é início da manhã (pós-QA E1.4, #372).

O registro de um cuidado previsto para um dia local posterior é recusado
("item de outro dia não vira feito hoje"). Testes que registram a próxima
ocorrência no instante real dependeriam da hora do dia em que rodam: entre o
último horário do dia e a meia-noite local, a próxima ocorrência é de amanhã.
Configurar a ILPI num fuso em que agora são 06:xx deixa os horários do dia
(08:00, 20:00) sempre à frente, no mesmo dia local, a qualquer hora do CI.
"""
from datetime import datetime, timezone


def fuso_de_manha(agora: datetime | None = None) -> str:
    """Nome IANA ``Etc/GMT±N`` em que a hora local de ``agora`` é 06:xx."""
    hora_utc = (agora or datetime.now(timezone.utc)).astimezone(timezone.utc).hour
    deslocamento = 6 - hora_utc  # horas a somar ao UTC
    if deslocamento > 14:
        deslocamento -= 24
    if deslocamento < -12:
        deslocamento += 24
    if deslocamento == 0:
        return "Etc/GMT"
    # Convenção POSIX do Etc/: o sinal é invertido (Etc/GMT-3 = UTC+3).
    return f"Etc/GMT{'-' if deslocamento > 0 else '+'}{abs(deslocamento)}"
