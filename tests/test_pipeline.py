"""Pruebas unitarias sintéticas del pipeline de anonimización, citas y validación."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import ensamblar_corpus as ec
import extraer_anonimizar as ea
import preparar
from auditar_fuentes import componentes
import evaluar_valid
from congelar_v2 import reparar_identificadores


class TestPipelineDatos(unittest.TestCase):
    def test_anonymize_removes_pii_and_keeps_public_entities(self) -> None:
        rol = "-".join(("C", "00000", "0000"))
        rut = ".".join(("00", "000", "000")) + "-0"
        correo = "buzon" + "@" + "example.invalid"
        tribunal = "99o Juzgado Civil de Ciudad Ficticia"
        meta = ea.CauseMeta(
            rol=rol, tribunal_slug="tribunal-de-prueba", tribunal_text=tribunal,
            caratulado="ENTIDAD FICTICIA/SUJETO FICTICIO",
            procedimiento="Ejecutivo", materia="Pagaré",
            litigantes=[("[DEMANDADO]", "SUJETO FICTICIO")],
            source_path=Path("/tmp/ficticio.txt"),
        )
        raw = (
            f"JUZGADO : {tribunal}\nCAUSA ROL : {rol}\n"
            f"CARATULADO : {meta.caratulado}\n"
            "Como se pide, ofíciese al Servicio Electoral para informar domicilio "
            f"de don Sujeto Ficticio, RUT {rut}, correo {correo}.\n"
            "Firmante Ficticio\nJuez\nPJUD\nOnce de marzo\n11:00 UTC-3\n"
            "Este documento tiene firma electrónica en http://verificadoc.pjud.cl Código: ABCD1234\n"
        )
        clean, warnings = ea.anonymize_text(raw, meta)
        self.assertEqual(warnings, [])
        for dato in (rut, rol, correo, tribunal, "Firmante Ficticio", "Sujeto Ficticio"):
            self.assertNotIn(dato, clean)
        self.assertNotIn("verificadoc.pjud.cl", clean)
        self.assertIn("Servicio Electoral", clean)
        self.assertIn("[TRIBUNAL]", clean)
        self.assertIn("[ROL]", clean)

    def test_preserva_autorizacion_en_cuerpo_y_aparta_seriales(self):
        meta = ea.CauseMeta("", "", "", "", "", "", [], Path("/tmp/sintetico"))
        raw = ("Se autoriza al ejecutante a participar en el remate. "
               "Chasis: DEMO000000. Comparezca en https://meet.google.com/sala-ficticia")
        limpio, alertas = ea.anonymize_text(raw, meta)
        self.assertIn("Se autoriza al ejecutante a participar en el remate", limpio)
        self.assertIn("identificador_vehiculo", alertas)
        self.assertNotIn("sala-ficticia", limpio)

    def test_verify_citations(self) -> None:
        frag = "Como se pide, ofíciese vía interconexión solo al Servicio Electoral."
        ok_resp = "El tribunal ordenó oficiar al organismo indicado: «ofíciese vía interconexión solo al Servicio Electoral»."
        bad_resp = "El tribunal ordenó «remátese de inmediato el inmueble»."
        self.assertEqual(ec.verify_citations(frag, ok_resp, "ofíciese vía interconexión solo al Servicio Electoral")[0], True)
        self.assertEqual(ec.verify_citations(frag, bad_resp, "")[0], False)

    def test_citas_exigen_texto_literal(self):
        self.assertFalse(ec.verify_citations("Notifíquese.", "«Notifiquese»", "Notifíquese")[0])
        self.assertFalse(ec.verify_citations("Notifíquese.", "Sin cita", "")[0])

    def test_custodia_en_valid_y_test_reservado(self):
        num = "001" + "-" + "0000"
        r = dict(particion="valid", fragmento="Custodia " + num, respuesta="«Custodia " + num + "»",
                 cita_literal="Custodia " + num, pregunta="¿Qué se custodió?", resumen_procesal="Custodia")
        nuevo = reparar_identificadores(r)
        self.assertEqual(nuevo["fragmento"], "Custodia [NUM_CUSTODIA]")
        self.assertEqual(nuevo["cita_literal"], nuevo["fragmento"])
        self.assertIn(nuevo["cita_literal"], nuevo["respuesta"])
        self.assertEqual(reparar_identificadores(dict(r, particion="test"))["fragmento"], r["fragmento"])

    def test_agrupa_causas_vinculadas_a_traves_de_terceros(self):
        claves = {"a": {"propia_a", "comun"}, "b": {"comun", "anexo"},
                  "c": {"anexo"}, "d": {"propia_d"}}
        familias = {frozenset(f) for f in componentes(claves)}
        self.assertEqual(familias, {frozenset("abc"), frozenset("d")})

    def test_oficio_interno_con_guion_discrecional_y_ano_ocr(self):
        num = "000" + "\u00ad" + "0000"
        raw = f"Of. N° {num}/ SITCI y N° {num}0/ interno"
        self.assertIn("oficio_interno", ec.has_residual_pii(raw))
        meta = ea.CauseMeta("", "", "", "", "", "", [], Path("/tmp/sintetico"))
        limpio, _ = ea.anonymize_text(raw, meta)
        self.assertEqual(limpio.count("[NUM_OFICIO]"), 2)
        self.assertNotIn(num, limpio)
        self.assertFalse(ec.has_residual_pii(limpio))

    def test_rechaza_juicios_duplicados(self):
        with self.assertRaisesRegex(ValueError, "duplicados"):
            evaluar_valid.por_id([{"id": "demo"}, {"id": "demo"}])

    def test_preparar_validates_sinteticos(self) -> None:
        filas = preparar.validar(ROOT / "ejemplos" / "sinteticos.jsonl")
        self.assertEqual(len(filas), 4)
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "mlx"
            preparar.exportar(filas, out)
            train_lines = (out / "train.jsonl").read_text(encoding="utf-8").splitlines()
            valid_lines = (out / "valid.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(train_lines), 2)
            self.assertEqual(len(valid_lines), 1)
            for line in train_lines + valid_lines:
                obj = json.loads(line)
                self.assertEqual(list(obj.keys()), ["messages"])


if __name__ == "__main__":
    unittest.main()
