import { PageHeader } from '../../components/shared/States'
import { useLocale } from '../../i18n/locale'
import type { Account } from '../../services/api/session'
import '../learning_dna/learning_dna.css'
import { StudentEducationView } from './StudentEducation'
import { TeacherEducationView } from './TeacherEducation'

export default function EducationHubPage({ account }: { account: Account }) {
  const { t } = useLocale()
  const isTeacher = account.role === 'teacher'
  return (
    <div className="flow" style={{ maxWidth: '1080px', gap: '20px' }}>
      <PageHeader
        eyebrow={
          isTeacher
            ? t('AxiomArc Education · Teacher', 'AxiomArc शिक्षा · शिक्षक')
            : t('AxiomArc Education · Student', 'AxiomArc शिक्षा · छात्र')
        }
        title={
          isTeacher
            ? t('Education & Examination Studio', 'शिक्षा एवं परीक्षा स्टूडियो')
            : t(
                'Study Plans, Exams & Readiness',
                'अध्ययन योजना, परीक्षा एवं तैयारी',
              )
        }
        subtitle={
          isTeacher
            ? t(
                'Question Vault, AI Teacher Copilot, Exam Studio, Classroom Heatmap, and Adaptive Assignments—powered by SymPy and Learning DNA.',
                'प्रश्न बैंक, शिक्षक कोपायलट, परीक्षा स्टूडियो, कक्षा हीटमैप और अनुकूलित असाइनमेंट।',
              )
            : t(
                'Plan your study schedule, take server-timed mock exams, evaluate handwritten sheets, and track evidence-based Exam Readiness.',
                'अध्ययन योजना बनाएँ, समयबद्ध मॉक परीक्षा दें और प्रमाण-आधारित परीक्षा तैयारी देखें।',
              )
        }
      />
      {isTeacher ? <TeacherEducationView /> : <StudentEducationView />}
    </div>
  )
}
