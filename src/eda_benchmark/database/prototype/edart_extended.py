"""Estensione conservativa di EDArt con ground truth event-level delle SCR."""

import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.signal import dimpulse, lfilter


PROJECT_ROOT = Path(__file__).resolve().parents[4]
EDA_WORKSPACE_ROOT = PROJECT_ROOT.parent
EDART_SEARCH_PATHS = (
    PROJECT_ROOT / "external",
    EDA_WORKSPACE_ROOT / "tool" / "EDArt_python",
)
EDART_PACKAGE_ROOT = next(
    (
        candidate
        for candidate in EDART_SEARCH_PATHS
        if (candidate / "EDArt_python" / "EDArt.py").is_file()
    ),
    None,
)
if EDART_PACKAGE_ROOT is None:
    raise ImportError("EDArt_python non trovato nel progetto.")
sys.path.insert(0, str(EDART_PACKAGE_ROOT))

from EDArt_python.EDArt import EDArt


@dataclass(frozen=True, slots=True)
class SCREventGroundTruth:
    """Ground truth di una singola risposta SCR sintetica."""

    numero_evento: int
    driver_sample: int
    onset_sample_gt: int
    peak_sample_gt: int
    amplitude_gt_us: float


class EDArtExtended:
  

    @staticmethod
    def gen_phasic_with_ground_truth(
        duration_s: float,
        lambda_scr_s: float,
        snr_db: float,
        fs: float,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[SCREventGroundTruth]]:
        """Replica ``EDArt.gen_phasic`` e registra posizione e ampiezza delle SCR."""

        if duration_s <= 0 or lambda_scr_s <= 0 or fs <= 0:
            raise ValueError("Durata, lambda SCR e frequenza devono essere positive.")
        if not np.isfinite(snr_db):
            raise ValueError("L'SNR deve essere finito.")

        number_samples = int(duration_s * fs)

        mean_phasic_log = -0.496
        standard_deviation_phasic_log = 0.200
        tau1 = np.random.uniform(2.0, 4.0) 
        tau0 = 0.7
        rate_1 = 1.0 / min(tau1, tau0)
        rate_0 = 1.0 / max(tau1, tau0)
        period = 1.0 / fs

        #coefficienti del filtro digitale che rappresenta la risposta di Bateman
        denominator = np.array([
            (rate_1 * period + 2.0) * (rate_0 * period + 2.0),
            2.0 * rate_1 * rate_0 * period**2 - 8.0,
            (rate_1 * period - 2.0) * (rate_0 * period - 2.0),
        ]) / ((rate_1 - rate_0) * period**2)
        numerator = np.array([1.0, 2.0, 1.0])

        response = dimpulse((numerator, denominator, 1), n=1000)[1][0].flatten()

        peak_offset = int(np.argmax(response))
        #--------------------Modifica 1---------------------------------

        peak_height = float(response[peak_offset])
        if peak_height <= 0.0 or not np.isfinite(peak_height):
            raise RuntimeError("Risposta impulsiva SCR non valida.")
        #---------------------------------------------------------------
        current_sample = 0.0
        smna = np.zeros(number_samples, dtype=float)
        #----------------------Modifica 2-----------------------------------
        events: list[SCREventGroundTruth] = []
        #------------------------------------------------------------------
        while current_sample < number_samples:
            interval_samples = int(round(np.random.exponential(lambda_scr_s))) * fs

            if current_sample == 0 and interval_samples < 3 * fs:
                continue
            if interval_samples < fs:
                continue

            current_sample += interval_samples
        #----------------------3-------------------------
            driver_sample = int(current_sample)
        #----------------------------------------
        
            if driver_sample >= number_samples:
                break

            peak_sample = driver_sample + peak_offset
            # Gli eventi successivi possono soltanto cadere piu' avanti nel
            # tempo: se questo picco e' gia' fuori dal segnale, terminiamo la
            # generazione senza inserire un impulso SCR troncato.
            if peak_sample >= number_samples:
                break

            amplitude = float(10.0 ** np.random.normal(
                mean_phasic_log, standard_deviation_phasic_log
            ))


            smna[driver_sample] = amplitude / peak_height
        #--------------------4-------------------------
            events.append(SCREventGroundTruth(
                numero_evento=len(events) + 1,
                driver_sample=driver_sample,
                onset_sample_gt=driver_sample,
                peak_sample_gt=peak_sample,
                amplitude_gt_us=amplitude,
            ))
        #--------------------------------------------------
        phasic = lfilter(numerator, denominator, smna)

        sigma = float(np.std(phasic, ddof=0)) / np.sqrt(10.0 ** (snr_db / 10.0))
        #---------------------------5-----------------
        noise = sigma * np.random.randn(number_samples)
        #----------------------------------------------------
        return phasic, noise, smna, events

    @staticmethod
    def gen_eda(
        lambda_scr: float,
        lambda_art: float,
        snr: float,
        duration_s: float,
        fs: float,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray,
               np.ndarray, np.ndarray, list[SCREventGroundTruth]]:
        """Restituisce i sette output EDArt originali più gli eventi SCR."""

        phasic, noise, smna, events = EDArtExtended.gen_phasic_with_ground_truth(
            duration_s, lambda_scr, snr, fs
        )

        tonic = np.asarray(EDArt.gen_tonic(duration_s, fs), dtype=float)
        artifact_matrix, artifact_driver, _ = EDArt.gen_prob_states(
            lambda_art, duration_s, fs
        )
        artifact = np.sum(np.asarray(artifact_matrix, dtype=float), axis=1)
        observed = tonic + phasic + artifact + noise
        return (observed, tonic, phasic, smna, noise, artifact,
                np.asarray(artifact_driver, dtype=float), events)

    @staticmethod
    def gen_eda_clean(
        lambda_scr: float,
        duration_s: float,
        fs: float,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray,
               np.ndarray, np.ndarray, list[SCREventGroundTruth]]:
        """Equivalente conservativo di ``gen_edaClean``, con ground truth."""

        phasic, _, smna, events = EDArtExtended.gen_phasic_with_ground_truth(
            duration_s, lambda_scr, 100.0, fs
        )
        tonic = np.asarray(EDArt.gen_tonic(duration_s, fs), dtype=float)
        zeros = np.zeros_like(phasic)
        observed = tonic + phasic
        return observed, tonic, phasic, smna, zeros, zeros, zeros, events
