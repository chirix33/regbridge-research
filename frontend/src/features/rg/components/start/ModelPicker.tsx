/** Step 3 for your own documents: the model a live run uses, one radio card per model from `GET /live/models`. */
import { CheckCircleSolid } from "iconoir-react";
import { useId } from "react";

import type { LiveCatalogue } from "../../live";
import { formatLicence } from "./licence";

interface ModelPickerProps {
  catalogue: LiveCatalogue;
  /** The model the run will use (see `effectiveModel`). */
  value: string | null;
  onChange: (modelId: string) => void;
  labelledBy: string;
  describedBy?: string;
}

export function ModelPicker({ catalogue, value, onChange, labelledBy, describedBy }: ModelPickerProps) {
  const base = useId();
  return (
    <div className="rgs-models" role="radiogroup" aria-labelledby={labelledBy} aria-describedby={describedBy}>
      {catalogue.models.map((model) => {
        const selected = model.id === value;
        const unavailable = !model.available;
        // Name each radio by its plain model name (and "default"); the provider line is its description.
        const nameId = `${base}-${model.id}-name`;
        const metaId = `${base}-${model.id}-meta`;
        return (
          <label key={model.id} className="rgs-model" data-selected={selected} data-disabled={unavailable}>
            <input
              type="radio"
              name="model"
              value={model.id}
              checked={selected}
              disabled={unavailable}
              onChange={() => onChange(model.id)}
              aria-labelledby={nameId}
              aria-describedby={metaId}
            />
            <span className="rgs-model-name" id={nameId}>
              {model.label}
              {model.id === catalogue.default_model ? (
                <>
                  {" "}
                  <span className="rgs-model-default">default</span>
                </>
              ) : null}
            </span>{" "}
            <span className="rgs-model-meta" id={metaId}>
              {unavailable ? "Not configured on this deployment" : [model.provider, formatLicence(model.licence) ? `${formatLicence(model.licence)} licence` : null].filter(Boolean).join(" · ")}
            </span>
            <CheckCircleSolid className="rgs-tick" aria-hidden="true" width={20} height={20} />
          </label>
        );
      })}
    </div>
  );
}
