import light from '../../assets/brand/logo-light.png'
import dark from '../../assets/brand/logo-dark.png'
import mark from '../../assets/brand/logo-mark.png'

type BrandLogoProps = {
  variant?: 'full' | 'mark'
  appearance?: 'light' | 'dark'
  className?: string
  alt?: string
}

export function BrandLogo({
  variant = 'full',
  appearance = 'light',
  className,
  alt = 'AxiomArc',
}: BrandLogoProps) {
  const compact = variant === 'mark'
  return (
    <img
      src={compact ? mark : appearance === 'dark' ? dark : light}
      alt={alt}
      width={compact ? 1024 : 910}
      height={compact ? 1024 : 200}
      className={className}
    />
  )
}
