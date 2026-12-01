import { memo, useState } from "react";

type Props = {
  champion: string;
  size?: number;
  isSelf?: boolean;
  className?: string;
  alt?: string;
};
export const Portrait = memo(function Portrait({
  champion,
  size = 32,
  isSelf = false,
  className = "",
  alt,
}: Props) {
  const [failed, setFailed] = useState(false);
  return (
    <img
      className={`portrait ${isSelf ? "portrait-self" : ""} ${className}`}
      src={
        failed
          ? "/assets/portrait-placeholder.svg"
          : `/assets/champions/${encodeURIComponent(champion)}.png`
      }
      width={size}
      height={size}
      alt={alt ?? champion}
      decoding="async"
      onError={() => {
        if (!failed) setFailed(true);
      }}
    />
  );
});
