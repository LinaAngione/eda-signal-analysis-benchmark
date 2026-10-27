"""Explicit, lossless mapping from the historical Italian database schema."""

# Order respects foreign-key dependencies when copying rows.
TABLE_NAMES = {
    "configurazione_edart": "edart_configuration",
    "generazione": "generation",
    "segnale_eda": "eda_signal",
    "evento_scr_gt": "ground_truth_scr_event",
    "tool_eda": "eda_tool",
    "configurazione_tool": "tool_configuration",
    "esecuzione_tool": "tool_execution",
    "evento_scr_tool": "detected_scr_event",
    "configurazione_valutazione": "evaluation_configuration",
    "valutazione_esecuzione": "execution_evaluation",
    "abbinamento_evento": "event_match",
}

COLUMN_NAMES = {
    "id_config_edart": "edart_configuration_id",
    "codice_scenario": "scenario_code",
    "descrizione": "description",
    "numero_segnali_previsti": "planned_signal_count",
    "snr_target_db": "target_snr_db",
    "durata_s": "duration_s",
    "frequenza_campionamento_hz": "sampling_rate_hz",
    "id_generazione": "generation_id",
    "indice_generazione": "generation_index",
    "data_generazione": "generated_at",
    "snr_effettivo_db": "effective_snr_db",
    "numero_scr_effettivo": "actual_scr_count",
    "numero_artefatti_effettivo": "actual_artifact_count",
    "stato": "status",
    "messaggio_errore": "error_message",
    "id_segnale": "signal_id",
    "numero_campioni": "sample_count",
    "formato_dati": "data_format",
    "percorso_file": "file_path",
    "percorso_immagine": "image_path",
    "id_evento_gt": "ground_truth_event_id",
    "numero_evento": "event_number",
    "id_tool": "tool_id",
    "codice_tool": "tool_code",
    "nome": "name",
    "linguaggio": "language",
    "id_config_tool": "tool_configuration_id",
    "nome_configurazione": "configuration_name",
    "versione_tool": "tool_version",
    "algoritmo": "algorithm",
    "campo_picco": "peak_field",
    "campo_ampiezza": "amplitude_field",
    "parametri_json": "parameters_json",
    "ambiente_json": "environment_json",
    "data_registrazione": "registered_at",
    "note": "notes",
    "id_esecuzione_tool": "execution_id",
    "numero_ripetizione": "repetition_number",
    "data_inizio": "started_at",
    "data_fine": "finished_at",
    "tempo_esecuzione_ms": "execution_time_ms",
    "percorso_output": "output_path",
    "id_evento_tool": "detected_event_id",
    "dati_originali_json": "original_data_json",
    "id_config_valutazione": "evaluation_configuration_id",
    "tolleranza_picco_s": "peak_tolerance_s",
    "strategia_matching": "matching_strategy",
    "id_valutazione": "evaluation_id",
    "data_valutazione": "evaluated_at",
    "id_abbinamento": "match_id",
    "numero_evento_gt": "ground_truth_event_number",
    "numero_evento_tool": "detected_event_number",
    "errore_picco_campioni": "peak_error_samples",
    "errore_picco_s": "peak_error_s",
    "errore_ampiezza_us": "amplitude_error_us",
    "errore_assoluto_ampiezza_us": "absolute_amplitude_error_us",
    "numero_eventi_gt": "ground_truth_event_count",
    "numero_eventi_tool": "detected_event_count",
    "veri_positivi": "true_positives",
    "falsi_positivi": "false_positives",
    "falsi_negativi": "false_negatives",
    "precisione": "precision",
    "richiamo": "recall",
    "mae_picco_s": "peak_mae_s",
    "rmse_picco_s": "peak_rmse_s",
    "bias_picco_s": "peak_bias_s",
    "mae_ampiezza_us": "amplitude_mae_us",
    "rmse_ampiezza_us": "amplitude_rmse_us",
    "bias_ampiezza_us": "amplitude_bias_us",
}

VIEW_NAMES = {
    "vista_confronto_eventi": "event_comparison_view",
    "vista_metriche_valutazione": "evaluation_metrics_view",
}

STATUS_VALUES = {
    "IN_CORSO": "IN_PROGRESS",
    "COMPLETATA": "COMPLETED",
    "FALLITA": "FAILED",
}


def translate_value(table: str, column: str, value: object) -> object:
    """Translate only controlled codes; never alter scientific data or paths."""
    if table in {"generazione", "esecuzione_tool"} and column == "stato":
        return STATUS_VALUES[value]
    if table == "segnale_eda" and column == "formato_dati" and value == "NPZ_COMPRESSO":
        return "NPZ_COMPRESSED"
    return value
