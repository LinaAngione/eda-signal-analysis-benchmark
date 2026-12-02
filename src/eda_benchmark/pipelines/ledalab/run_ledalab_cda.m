function [ledalab_version, processing_ms, native_scr_count] = run_ledalab_cda( ...
        input_file, output_file, ledalab_dir, ...
        amplitude_min_us, optimize_initial_values)
% Esegue Ledalab CDA ed esporta il picco della SCR ricostruita e l'ampiezza.

if nargin < 4
    amplitude_min_us = 0.01;
end
if nargin < 5
    optimize_initial_values = 2;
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
if ~isscalar(optimize_initial_values) ...
        || ~isfinite(optimize_initial_values) ...
        || optimize_initial_values < 0 ...
        || optimize_initial_values ~= floor(optimize_initial_values)
    error('Il numero di valori iniziali deve essere un intero non negativo.');
end

addpath(ledalab_dir);
% Carica il segnale e inizializza Ledalab senza includere l'importazione nel
% tempo di elaborazione. CDA viene poi eseguita sui dati gia' in memoria.
Ledalab(input_file, 'open', 'text', 'analyze', 'none');

global leda2
processing_timer = tic;
sdeco(optimize_initial_values);

if isempty(leda2) || ~isfield(leda2, 'analysis') ...
        || isempty(leda2.analysis) ...
        || ~isfield(leda2.analysis, 'method') ...
        || ~strcmp(leda2.analysis.method, 'sdeco') ...
        || ~isfield(leda2.analysis, 'peakTime') ...
        || ~isfield(leda2.analysis, 'amp')
    error('Ledalab non ha prodotto i risultati CDA richiesti.');
end

% peakTime e' il picco della SCR ricostruita. impulsePeakTime rappresenta
% invece il picco del driver e non viene usato nel benchmark.
peak_time_s = leda2.analysis.peakTime(:);
amplitude_us = leda2.analysis.amp(:);
sampling_rate_hz = leda2.data.samplingrate;
number_samples = leda2.data.N;
peak_sample = round(peak_time_s * sampling_rate_hz);

valid = isfinite(peak_time_s) & isfinite(amplitude_us) ...
    & amplitude_us >= amplitude_min_us ...
    & peak_sample >= 0 & peak_sample < number_samples;
peak_time_s = peak_time_s(valid);
amplitude_us = amplitude_us(valid);
peak_sample = int64(peak_sample(valid));

[~, order] = sortrows([double(peak_sample), -amplitude_us], [1 2]);
peak_sample = peak_sample(order);
peak_time_s = peak_time_s(order);
amplitude_us = amplitude_us(order);

% Il matching del benchmark rappresenta ogni posizione temporale una sola
% volta. Se piu' componenti CDA ricostruite hanno esattamente lo stesso picco,
% conserva quella con ampiezza maggiore.
if ~isempty(peak_sample)
    keep = [true; diff(double(peak_sample)) ~= 0];
    peak_sample = peak_sample(keep);
    peak_time_s = peak_time_s(keep);
    amplitude_us = amplitude_us(keep);
end
processing_ms = toc(processing_timer) * 1000;

results = table(peak_sample(:), peak_time_s(:), amplitude_us(:), ...
    'VariableNames', {'peak_sample', 'peak_time_s', 'amplitude_us'});
writetable(results, output_file);

native_scr_count = [];
if nargout ~= 2
    native_scr_count = export_native_scr_count('CDA', amplitude_min_us, output_file);
    fprintf('LEDALAB_NATIVE_SCR_COUNT=%d\n', native_scr_count);
end
ledalab_version = leda2.intern.versiontxt;
fprintf('LEDALAB_VERSION=%s\n', ledalab_version);
fprintf('LEDALAB_PROCESSING_MS=%.17g\n', processing_ms);
end
