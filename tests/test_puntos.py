"""Pruebas de punto-en-polígono (geocerca) para Viajes y zonas.

Resultado esperado documentado para cada punto de prueba. Las zonas son la
propuesta de Flota (ApiFlota, docs/semilla.md); ver docs/zonas-semilla.md.

Caso | Punto (lat, lng) | Resultado esperado
-----|------------------|-------------------
P1 | Dentro zona prohibida  | permitida: false, zona: "Prohibida Centro"
P2 | Dentro zona recargo    | permitida: true, zona: "Recargo Oriente"
P3 | Dentro zona parqueo    | permitida: true, zona: "Parqueo Sur"
P4 | Fuera de todas         | permitida: true, zonas: []
P5 | Borde compartido       | permitida: true, zonas: Occidente y Sur

Estas coordenadas están dentro de los polígonos definidos en
services/viajes-crud/app/db/seed.py (fuente de verdad), acordados con Flota.
"""

from __future__ import annotations

from typing import Any, Dict

import pytest


# Puntos de prueba con resultado esperado documentado.
PUNTOS_PRUEBA = [
    {
        "nombre": "Dentro zona prohibida",
        "lat": 4.7110,
        "lng": -74.07165,
        "esperado_permitida": False,
        "esperado_zonas": ["Prohibida Centro"],
        "esperado_tipos": ["prohibida"],
    },
    {
        "nombre": "Dentro zona recargo",
        "lat": 4.7110,
        "lng": -74.0702,
        "esperado_permitida": True,
        "esperado_zonas": ["Recargo Oriente"],
        "esperado_tipos": ["recargo"],
    },
    {
        "nombre": "Dentro zona parqueo",
        "lat": 4.7092,
        "lng": -74.0720,
        "esperado_permitida": True,
        "esperado_zonas": ["Parqueo Sur"],
        "esperado_tipos": ["parqueo"],
    },
    {
        "nombre": "Fuera de todas las zonas",
        "lat": 4.7125,
        "lng": -74.0721,
        "esperado_permitida": True,
        "esperado_zonas": [],
        "esperado_tipos": [],
    },
    {
        "nombre": "Borde compartido entre los dos parqueos",
        "lat": 4.7090,
        "lng": -74.0730,
        "esperado_permitida": True,
        "esperado_zonas": ["Parqueo Occidente", "Parqueo Sur"],
        "esperado_tipos": ["parqueo"],
    },
]


def _verificar(zona_repo, lat: float, lng: float) -> Dict[str, Any]:
    """Normaliza la respuesta del repositorio al contrato {permitida, zonas}.

    `ZonaRepository.verificar` devuelve `zonas` como objetos `ZonaResumen`; aquí
    se exponen como dicts para poder leer `nombre`/`tipo` de forma uniforme.
    """
    resultado = zona_repo.verificar(lat, lng)
    zonas = [
        z if isinstance(z, dict) else {"id": z.id, "nombre": z.nombre, "tipo": z.tipo}
        for z in resultado["zonas"]
    ]
    return {"permitida": resultado["permitida"], "zonas": zonas}


@pytest.mark.parametrize("caso", PUNTOS_PRUEBA)
def test_verificar_punto_resultado_esperado(zona_repo, caso: Dict[str, Any]):
    """Verifica que la verificación de geocercas da el resultado esperado por punto."""
    resultado = _verificar(zona_repo, caso["lat"], caso["lng"])

    # Permitida esperada
    assert resultado["permitida"] == caso["esperado_permitida"], (
        f"[{caso['nombre']}] Se esperaba permitida={caso['esperado_permitida']} "
        f"pero se obtuvo {resultado['permitida']}"
    )

    # Zonas encontradas
    nombres_encontrados = [z["nombre"] for z in resultado["zonas"]]
    tipos_encontrados = [z["tipo"] for z in resultado["zonas"]]

    for nombre_esperado in caso["esperado_zonas"]:
        assert nombre_esperado in nombres_encontrados, (
            f"[{caso['nombre']}] Se esperaba la zona '{nombre_esperado}' pero se obtuvo {nombres_encontrados}"
        )

    for tipo_esperado in caso["esperado_tipos"]:
        assert tipo_esperado in tipos_encontrados, (
            f"[{caso['nombre']}] Se esperaba una zona de tipo '{tipo_esperado}' pero se obtuvo {tipos_encontrados}"
        )

    # Si está dentro de una zona prohibida, NO debe estar permitida
    if "prohibida" in tipos_encontrados:
        assert resultado["permitida"] is False, (
            f"[{caso['nombre']}] Un punto dentro de zona prohibida no debe ser permitida"
        )


def test_verificar_punto_prohibida_no_permitida(zona_repo):
    """Caso crítico: un punto dentro de zona prohibida debe dar permitida=false."""
    resultado = _verificar(zona_repo, 4.7110, -74.07165)
    assert resultado["permitida"] is False
    assert any(z["tipo"] == "prohibida" for z in resultado["zonas"])
    assert any("Prohibida" in z["nombre"] for z in resultado["zonas"])


def test_verificar_punto_fuera_todas_permitida(zona_repo):
    """Caso crítico: un punto fuera de todas las zonas debe dar permitida=true."""
    resultado = _verificar(zona_repo, 4.7125, -74.0721)
    assert resultado["permitida"] is True
    assert resultado["zonas"] == []
