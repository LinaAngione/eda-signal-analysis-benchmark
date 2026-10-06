function run_ledalab_cda_batch(manifest_file, summary_file, ledalab_dir, ...
        amplitude_min_us, optimize_initial_values)
% Esegue CDA su piu' file mantenendo una singola sessione MATLAB.

manifest = readtable(manifest_file, 'Delimiter', ',', ...
    'VariableNamingRule', 'preserve', 'TextType', 'string');
required = {'signalid', 'inputfile', 'outputfile'};
if ~all(ismember(required, manifest.Properties.VariableNames))
    error('Manifest CDA privo delle colonne richieste.');
end

number_rows = height(manifest);
signal_id = manifest.signalid;
status = strings(number_rows, 1);
ledalab_version = strings(number_rows, 1);
processing_ms = nan(number_rows, 1);
error_message = strings(number_rows, 1);

for row = 1:number_rows
    try
        [version_found, elapsed_ms] = run_ledalab_cda( ...
            char(manifest.inputfile(row)), ...
            char(manifest.outputfile(row)), ...
            ledalab_dir, amplitude_min_us, optimize_initial_values);
        status(row) = "COMPLETATA";
        ledalab_version(row) = string(version_found);
        processing_ms(row) = elapsed_ms;
    catch error_details
        status(row) = "FALLITA";
        error_message(row) = string(getReport(error_details, 'extended', ...
            'hyperlinks', 'off'));
    end
end

summary = table(signal_id, status, ledalab_version, processing_ms, ...
    error_message);
writetable(summary, summary_file);
end
