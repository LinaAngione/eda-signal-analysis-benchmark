function [ledalab_version, processing_ms, native_scr_count] = run_ledalab_ttp( ...
        input_file, output_file, ledalab_dir, amplitude_min_us)
% Esegue Ledalab TTP ed esporta picco e ampiezza di ogni evento.

if nargin < 4
    amplitude_min_us = 0.01;
end

if ~isfile(input_file)
    error('File di input non trovato: %s', input_file);
end
if ~isfile(fullfile(ledalab_dir, 'Ledalab.m'))
    error('Installazione Ledalab non trovata: %s', ledalab_dir);
end
if ~isscalar(amplitude_min_us) || ~isfinite(amplitude_min_us) ...
        || amplitude_min_us < 0
    error('La soglia deve essere un numero finito non negativo.');
end

addpath(ledalab_dir);
Ledalab(input_file, 'open', 'text', 'analyze', 'none');

global leda2
if isempty(leda2) || ~isfield(leda2, 'trough2peakAnalysis')
    error('Ledalab non ha prodotto i risultati trough-to-peak.');
end

% L'importazione di Ledalab esegue gia' refresh_data, che smussa il
% segnale e rileva i picchi. Ripetiamo queste operazioni sui dati gia'
% caricati per misurare soltanto l'elaborazione, senza avvio MATLAB,
% caricamento del file o esportazione.
processing_timer = tic;
refresh_data(0);
ttp = leda2.trough2peakAnalysis;
valid = isfinite(ttp.peaktime_idx) & isfinite(ttp.peaktime) ...
    & isfinite(ttp.amp) & ttp.amp >= amplitude_min_us;
processing_ms = toc(processing_timer) * 1000;

peak_sample = int64(ttp.peaktime_idx(valid) - 1);
peak_time_s = ttp.peaktime(valid);
amplitude_us = ttp.amp(valid);

[peak_sample, order] = sort(peak_sample);
peak_time_s = peak_time_s(order);
amplitude_us = amplitude_us(order);

results = table(peak_sample(:), peak_time_s(:), amplitude_us(:), ...
    'VariableNames', {'peak_sample', 'peak_time_s', 'amplitude_us'});
writetable(results, output_file);

native_scr_count = [];
if nargout ~= 2
    native_scr_count = export_native_scr_count('TTP', amplitude_min_us, output_file);
    fprintf('LEDALAB_NATIVE_SCR_COUNT=%d\n', native_scr_count);
end
ledalab_version = leda2.intern.versiontxt;
fprintf('LEDALAB_VERSION=%s\n', ledalab_version);
fprintf('LEDALAB_PROCESSING_MS=%.17g\n', processing_ms);
end
