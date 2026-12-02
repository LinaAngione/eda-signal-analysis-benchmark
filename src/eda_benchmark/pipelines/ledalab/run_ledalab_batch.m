function run_ledalab_batch(manifest_file, summary_file, ledalab_dir, ...
        algorithm, amplitude_min_us, optimize_initial_values)
% Elabora tutti i segnali di una configurazione in una sola sessione MATLAB.

if nargin < 6
    optimize_initial_values = 2;
end
algorithm = upper(algorithm);
if ~strcmp(algorithm, 'TTP') && ~strcmp(algorithm, 'CDA')
    error('Algoritmo Ledalab non supportato: %s', algorithm);
end
manifest = readtable(manifest_file, 'Delimiter', ',', ...
    'VariableNamingRule', 'preserve', 'TextType', 'string');
required = {'signalid', 'inputfile', 'outputfile'};
if ~all(ismember(required, manifest.Properties.VariableNames))
    error('Manifest Ledalab privo delle colonne richieste.');
end

number_rows = height(manifest);
signal_id = manifest.signalid;
status = strings(number_rows, 1);
ledalab_version = strings(number_rows, 1);
processing_ms = nan(number_rows, 1);
native_scr_count = nan(number_rows, 1);
error_message = strings(number_rows, 1);

for row = 1:number_rows
    try
        if strcmp(algorithm, 'TTP')
            [version_found, elapsed_ms, count] = run_ledalab_ttp( ...
                char(manifest.inputfile(row)), ...
                char(manifest.outputfile(row)), ...
                ledalab_dir, amplitude_min_us);
        else
            [version_found, elapsed_ms, count] = run_ledalab_cda( ...
                char(manifest.inputfile(row)), ...
                char(manifest.outputfile(row)), ...
                ledalab_dir, amplitude_min_us, optimize_initial_values);
        end
        status(row) = "COMPLETED";
        ledalab_version(row) = string(version_found);
        processing_ms(row) = elapsed_ms;
        native_scr_count(row) = count;
    catch error_details
        status(row) = "FAILED";
        error_message(row) = string(getReport(error_details, 'extended', ...
            'hyperlinks', 'off'));
    end
end

summary = table(signal_id, status, ledalab_version, processing_ms, native_scr_count, ...
    error_message);
writetable(summary, summary_file);
end
