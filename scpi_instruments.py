# -*- coding: utf-8 -*-
"""
Script Python - Controle SCPI via LAN
  - Oscilloscope : Rohde & Schwarz RTB2004
  - Generateur   : Agilent 33521A

Prerequis :
    pip install pyvisa pyvisa-py

Ce script realise :
  1. Connexion aux deux instruments
  2. Configuration oscilloscope (2 canaux, amplitude, timebase)
  3. Configuration generateur (sinus, 5Vpp, 0V offset, sweep 10Hz -> 1MHz)
  4. Mesures peak-peak sur CH1 et CH2 + periode
  5. Sauvegarde des resultats dans un fichier CSV
"""

import pyvisa
import time
import csv
import os
from datetime import datetime


# =====================================================================
# 1. CONFIGURATION - adapte ces IPs a ton reseau
# =====================================================================

OSCILLO_IP   = "10.228.134.40"
GENERATOR_IP = "10.228.134.51"

OSCILLO_ADDR   = f"TCPIP0::{OSCILLO_IP}::5025::SOCKET"
GENERATOR_ADDR = f"TCPIP0::{GENERATOR_IP}::inst0::INSTR"

# Fichier CSV de sortie (cree dans le meme dossier que le script)
CSV_FICHIER = "mesures_scpi.csv"

# Liste des frequences du sweep (Hz)
FREQUENCES = [10, 100, 1000, 10000, 100000, 1000000]


# =====================================================================
# 2. CONNEXION / UTILITAIRES
# =====================================================================

def connect_instrument(address, nom="Instrument"):
    """Ouvre une connexion VISA vers un instrument SCPI."""
    rm = pyvisa.ResourceManager()
    print(f"Connexion a {nom}...")
    instr = rm.open_resource(address)
    instr.timeout = 10000
    if "SOCKET" in address:
        instr.read_termination  = "\n"
        instr.write_termination = "\n"
    idn = instr.query("*IDN?")
    print(f"  OK : {idn.strip()}")
    return instr


def deconnecter(instr, nom="Instrument"):
    """Ferme proprement la connexion."""
    instr.close()
    print(f"  Connexion {nom} fermee.")


def reset(instr):
    """Reinitialise l'instrument et vide la file d'erreurs."""
    instr.write("*RST")
    instr.write("*CLS")
    time.sleep(0.5)


def attendre_stable(secondes=0.5):
    """Laisse le temps a l'instrument de se stabiliser apres un changement."""
    time.sleep(secondes)


# =====================================================================
# 3. FONCTIONS - OSCILLOSCOPE R&S RTB2004
# =====================================================================

def oscillo_activer_canaux(osc, canaux_on, canaux_off=None):
    """
    Active les canaux listes dans canaux_on et desactive ceux dans canaux_off.
    Exemple : oscillo_activer_canaux(osc, [1, 2], [3, 4])
    """
    for ch in canaux_on:
        osc.write(f"CHAN{ch}:STAT ON")
        print(f"  Oscillo CH{ch} -> ON")
    if canaux_off:
        for ch in canaux_off:
            osc.write(f"CHAN{ch}:STAT OFF")
            print(f"  Oscillo CH{ch} -> OFF")


def oscillo_regler_amplitude(osc, canal, volts_par_div):
    """
    Regle l'echelle verticale (amplitude visible) d'un canal.
    Pour un signal 5Vpp -> 1V/div permet de voir le signal confortablement.
    """
    osc.write(f"CHAN{canal}:SCAL {volts_par_div}")
    print(f"  Oscillo CH{canal} echelle -> {volts_par_div} V/div")


def oscillo_regler_timebase(osc, freq_hz):
    """
    Adapte automatiquement la base de temps selon la frequence du signal.
    Cible : afficher environ 2 periodes a l'ecran.
    """
    periode = 1.0 / freq_hz
    # 2 periodes sur 10 divisions -> 2*T/10 = T/5 par division
    s_par_div = (periode * 2) / 10
    osc.write(f"TIM:SCAL {s_par_div}")
    print(f"  Oscillo timebase -> {s_par_div:.6f} s/div  (pour {freq_hz} Hz)")


def oscillo_mesure_pkpk(osc, canal):
    """
    Mesure la tension peak-peak sur un canal.
    Retourne la valeur en volts (float).
    """
    osc.write(f"MEAS{canal}:SOUR CH{canal}")
    osc.write(f"MEAS{canal}:MAIN PEAK")
    attendre_stable(0.3)
    valeur = osc.query(f"MEAS{canal}:RES?")
    try:
        v = float(valeur.strip())
    except ValueError:
        v = float("nan")
    print(f"  Oscillo CH{canal} Vpeak-peak = {v:.4f} V")
    return v


def oscillo_mesure_periode(osc, canal):
    """
    Mesure la periode du signal sur un canal.
    Retourne la valeur en secondes (float).
    """
    osc.write(f"MEAS{canal}:SOUR CH{canal}")
    osc.write(f"MEAS{canal}:MAIN PER")
    attendre_stable(0.3)
    valeur = osc.query(f"MEAS{canal}:RES?")
    try:
        p = float(valeur.strip())
    except ValueError:
        p = float("nan")
    print(f"  Oscillo CH{canal} Periode    = {p:.6f} s  ({1/p:.2f} Hz)" if p != 0 else "  Oscillo periode = N/A")
    return p


def oscillo_mesure_frequence(osc, canal):
    """
    Mesure la frequence du signal sur un canal.
    Retourne la valeur en Hz (float).
    """
    osc.write(f"MEAS{canal}:SOUR CH{canal}")
    osc.write(f"MEAS{canal}:MAIN FREQ")
    attendre_stable(0.3)
    valeur = osc.query(f"MEAS{canal}:RES?")
    try:
        f = float(valeur.strip())
    except ValueError:
        f = float("nan")
    print(f"  Oscillo CH{canal} Frequence  = {f:.2f} Hz")
    return f


# =====================================================================
# 4. FONCTIONS - GENERATEUR AGILENT 33521A
# =====================================================================

def gen_configurer_sinus(gen, freq_hz, amplitude_vpp=5.0, offset_v=0.0, canal=1):
    """
    Configure un signal sinusoidal sur le generateur.
      freq_hz       : frequence en Hz
      amplitude_vpp : amplitude peak-peak en V  (defaut : 5 Vpp)
      offset_v      : offset DC en V            (defaut : 0 V)
    """
    ch = f"SOUR{canal}"
    gen.write(f"{ch}:FUNC SIN")
    gen.write(f"{ch}:FREQ {freq_hz}")
    gen.write(f"{ch}:VOLT {amplitude_vpp}")
    gen.write(f"{ch}:VOLT:OFFS {offset_v}")
    print(f"  Gene CH{canal} -> SIN {freq_hz}Hz / {amplitude_vpp}Vpp / offset {offset_v}V")


def gen_sortie(gen, etat, canal=1):
    """Active (True) ou desactive (False) la sortie du generateur."""
    cmd = "ON" if etat else "OFF"
    gen.write(f"OUTP{canal} {cmd}")
    print(f"  Gene CH{canal} sortie -> {cmd}")


# =====================================================================
# 5. SAUVEGARDE CSV
# =====================================================================

def init_csv(fichier):
    """
    Cree le fichier CSV avec sa ligne d'en-tete.
    Si le fichier existe deja, il est ecrase.
    """
    with open(fichier, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow([
            "Timestamp",
            "Frequence_Hz",
            "Vpkpk_CH1_V",
            "Vpkpk_CH2_V",
            "Periode_CH1_s",
            "Frequence_mesuree_CH1_Hz"
        ])
    print(f"  Fichier CSV initialise : {fichier}")


def ecrire_csv(fichier, freq_hz, vpkpk_ch1, vpkpk_ch2, periode_ch1, freq_mesuree_ch1):
    """Ajoute une ligne de mesure dans le fichier CSV."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(fichier, mode="a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow([
            timestamp,
            freq_hz,
            f"{vpkpk_ch1:.4f}",
            f"{vpkpk_ch2:.4f}",
            f"{periode_ch1:.8f}",
            f"{freq_mesuree_ch1:.2f}"
        ])


# =====================================================================
# 6. PROGRAMME PRINCIPAL
# =====================================================================

if __name__ == "__main__":

    # ------------------------------------------------------------------
    # Connexion
    # ------------------------------------------------------------------
    print("=" * 60)
    print("  CONNEXION AUX INSTRUMENTS")
    print("=" * 60)

    osc = connect_instrument(OSCILLO_ADDR,   nom="Oscilloscope R&S RTB2004")
    gen = connect_instrument(GENERATOR_ADDR, nom="Generateur Agilent 33521A")

    # ------------------------------------------------------------------
    # Initialisation
    # ------------------------------------------------------------------
    print("\n" + "=" * 60)
    print("  INITIALISATION")
    print("=" * 60)

    reset(osc)
    reset(gen)

    # Oscilloscope : active CH1 (entree) et CH2 (sortie), eteint CH3/CH4
    print("\n--- Configuration oscilloscope ---")
    oscillo_activer_canaux(osc, canaux_on=[1, 2], canaux_off=[3, 4])

    # Reglage amplitude : 2V/div pour eviter le clamping sur un signal 5Vpp
    oscillo_regler_amplitude(osc, 1, 2.0)
    oscillo_regler_amplitude(osc, 2, 2.0)

    # Generateur : sinus 5Vpp, offset 0V, sortie activee
    print("\n--- Configuration generateur ---")
    gen_configurer_sinus(gen, freq_hz=FREQUENCES[0], amplitude_vpp=5.0, offset_v=0.0)
    gen_sortie(gen, True)

    # ------------------------------------------------------------------
    # Sweep en frequence + mesures + CSV
    # ------------------------------------------------------------------
    print("\n" + "=" * 60)
    print("  SWEEP EN FREQUENCE + MESURES")
    print("=" * 60)

    csv_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), CSV_FICHIER)
    init_csv(csv_path)

    for freq in FREQUENCES:
        print(f"\n--- Frequence : {freq} Hz ---")

        # Change la frequence sur le generateur
        gen_configurer_sinus(gen, freq_hz=freq, amplitude_vpp=5.0, offset_v=0.0)

        # Adapte la base de temps de l'oscillo
        oscillo_regler_timebase(osc, freq)

        # Laisse le signal se stabiliser
        attendre_stable(1.5)

        # Mesures sur CH1 (entree) et CH2 (sortie)
        vpkpk_ch1    = oscillo_mesure_pkpk(osc, 1)
        vpkpk_ch2    = oscillo_mesure_pkpk(osc, 2)
        periode_ch1  = oscillo_mesure_periode(osc, 1)
        freq_mes_ch1 = oscillo_mesure_frequence(osc, 1)

        # Sauvegarde dans le CSV
        ecrire_csv(csv_path, freq, vpkpk_ch1, vpkpk_ch2, periode_ch1, freq_mes_ch1)
        print(f"  -> Ligne enregistree dans {CSV_FICHIER}")

    # ------------------------------------------------------------------
    # Fin propre
    # ------------------------------------------------------------------
    print("\n" + "=" * 60)
    print("  FIN")
    print("=" * 60)

    gen_sortie(gen, False)          # coupe la sortie du generateur
    oscillo_activer_canaux(osc, canaux_on=[], canaux_off=[1, 2, 3, 4])

    print()
    deconnecter(osc, "Oscilloscope")
    deconnecter(gen, "Generateur")

    print(f"\nMesures sauvegardees dans : {csv_path}")
    print("Termine !")
