import { CheckCircle2, Plus, Save, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Badge } from "../components/ui/Badge";
import { Card, CardHeader } from "../components/ui/Card";
import { ErrorBanner, SkeletonBlock } from "../components/ui/Feedback";
import { careerosApi } from "../services/api";
import type {
  CandidateProfileUpdatePayload,
  EducationStatus,
  OpportunityCategory,
  SkillProficiency,
} from "../types/api";
import { CATEGORY_LABELS, GOV_CATEGORIES, formatToIST } from "../utils/format";

interface SkillDraft {
  name: string;
  category: string;
  proficiency: SkillProficiency;
  years_experience: string;
}

const INPUT_CLASS =
  "mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand/15";

const LABEL_CLASS = "block text-xs font-medium text-slate-700";

export function CandidateProfilePage() {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [dob, setDob] = useState("");
  const [nationality, setNationality] = useState("");
  const [homeState, setHomeState] = useState("");
  const [stateOfDomicile, setStateOfDomicile] = useState("");
  const [category, setCategory] = useState("");
  const [gender, setGender] = useState("");
  const [profileVersion, setProfileVersion] = useState<number>(1);

  const [degreeLevel, setDegreeLevel] = useState("");
  const [degree, setDegree] = useState("");
  const [specialization, setSpecialization] = useState("");
  const [university, setUniversity] = useState("");
  const [educationStatus, setEducationStatus] = useState<EducationStatus | "">("");
  const [graduationDate, setGraduationDate] = useState("");
  const [expectedGraduation, setExpectedGraduation] = useState("");
  const [resultWindow, setResultWindow] = useState("");
  const [cgpa, setCgpa] = useState("");
  const [cgpaScale, setCgpaScale] = useState("10.0");
  const [percentage, setPercentage] = useState("");
  const [activeBacklogs, setActiveBacklogs] = useState("");
  const [experienceMonths, setExperienceMonths] = useState("");
  const [certificatesInput, setCertificatesInput] = useState("");

  const [rolesInput, setRolesInput] = useState("");
  const [locationsInput, setLocationsInput] = useState("All India, Tamil Nadu");
  const [govCategories, setGovCategories] = useState<OpportunityCategory[]>(GOV_CATEGORIES);
  const [minCompensation, setMinCompensation] = useState("600000");
  const [dailyDigest, setDailyDigest] = useState(true);
  const [urgentAlerts, setUrgentAlerts] = useState(true);
  const [urgentDays, setUrgentDays] = useState("7");

  const [skills, setSkills] = useState<SkillDraft[]>([]);
  const [newSkillName, setNewSkillName] = useState("");
  const [newSkillCategory, setNewSkillCategory] = useState("");
  const [newSkillLevel, setNewSkillLevel] = useState<SkillProficiency>("INTERMEDIATE");

  const loadProfile = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const p = await careerosApi.getProfile();
      setFullName(p.full_name ?? "");
      setEmail(p.email ?? "");
      setPhone(p.phone ?? "");
      setDob(p.date_of_birth ?? "");
      setNationality(p.nationality ?? "");
      setHomeState(p.home_state ?? "");
      setStateOfDomicile(p.state_of_domicile ?? "");
      setCategory(p.category ?? "");
      setGender(p.gender ?? "");
      setProfileVersion(p.profile_version ?? 1);
      setDegreeLevel(p.degree_level ?? "");
      setDegree(p.degree ?? "");
      setSpecialization(p.specialization ?? "");
      setUniversity(p.university ?? "");
      setEducationStatus(p.education_status ?? "");
      setGraduationDate(p.graduation_date ?? "");
      setExpectedGraduation(p.expected_graduation_date ?? "");
      setResultWindow(p.result_availability_window ?? "");
      setCgpa(p.cgpa ?? "");
      setCgpaScale(p.cgpa_scale ?? "10.0");
      setPercentage(p.percentage ?? "");
      setActiveBacklogs(p.active_backlogs != null ? String(p.active_backlogs) : "");
      setExperienceMonths(p.total_experience_months != null ? String(p.total_experience_months) : "");
      setCertificatesInput((p.certificates ?? []).join(", "));
      setRolesInput(p.preferred_roles.join(", "));
      setLocationsInput(p.preferred_locations.join(", "));
      setGovCategories(p.preferred_gov_categories);
      setMinCompensation(p.min_compensation_annual ? String(Number(p.min_compensation_annual)) : "");
      setDailyDigest(p.monitoring_daily_digest);
      setUrgentAlerts(p.monitoring_urgent_alerts);
      setUrgentDays(String(p.urgent_alert_days_before));
      setSkills(
        p.skills.map((s) => ({
          name: s.name,
          category: s.category ?? "",
          proficiency: s.proficiency,
          years_experience: s.years_experience != null ? String(s.years_experience) : "",
        }))
      );
      setLastUpdated(p.updated_at);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load candidate profile.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadProfile();
  }, [loadProfile]);

  const toggleGovCategory = (cat: OpportunityCategory) => {
    setGovCategories((prev) =>
      prev.includes(cat) ? prev.filter((item) => item !== cat) : [...prev, cat]
    );
  };

  const addSkill = () => {
    const trimmed = newSkillName.trim();
    if (!trimmed) return;
    if (skills.some((s) => s.name.toLowerCase() === trimmed.toLowerCase())) {
      setNewSkillName("");
      return;
    }
    setSkills((prev) => [
      ...prev,
      {
        name: trimmed,
        category: newSkillCategory.trim(),
        proficiency: newSkillLevel,
        years_experience: "",
      },
    ]);
    setNewSkillName("");
    setNewSkillCategory("");
  };

  const removeSkill = (name: string) => {
    setSkills((prev) => prev.filter((s) => s.name !== name));
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setSaveMessage(null);

    const payload: CandidateProfileUpdatePayload = {
      full_name: fullName.trim() || null,
      email: email.trim() || null,
      phone: phone.trim() || null,
      date_of_birth: dob || null,
      nationality: nationality.trim() || null,
      home_state: homeState.trim() || null,
      state_of_domicile: stateOfDomicile.trim() || null,
      category: category.trim() || null,
      gender: gender.trim() || null,
      degree_level: degreeLevel.trim() || null,
      degree: degree.trim() || null,
      specialization: specialization.trim() || null,
      university: university.trim() || null,
      education_status: educationStatus || null,
      graduation_date: graduationDate || null,
      expected_graduation_date: expectedGraduation || null,
      result_availability_window: resultWindow.trim() || null,
      cgpa: cgpa.trim() ? Number(cgpa) : null,
      cgpa_scale: cgpaScale.trim() ? Number(cgpaScale) : 10,
      percentage: percentage.trim() ? Number(percentage) : null,
      active_backlogs: activeBacklogs.trim() ? Number(activeBacklogs) : null,
      total_experience_months: experienceMonths.trim() ? Number(experienceMonths) : null,
      certificates: certificatesInput
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
      preferred_roles: rolesInput
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
      preferred_locations: locationsInput
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
      preferred_gov_categories: govCategories,
      min_compensation_annual: minCompensation.trim() ? Number(minCompensation) : null,
      compensation_currency: "INR",
      monitoring_daily_digest: dailyDigest,
      monitoring_urgent_alerts: urgentAlerts,
      urgent_alert_days_before: Math.min(60, Math.max(1, Number(urgentDays) || 7)),
      skills: skills.map((s) => ({
        name: s.name.trim(),
        category: s.category.trim() || null,
        proficiency: s.proficiency,
        years_experience: s.years_experience.trim() ? Number(s.years_experience) : null,
      })),
    };

    try {
      const updated = await careerosApi.updateProfile(payload);
      setLastUpdated(updated.updated_at);
      setProfileVersion(updated.profile_version);
      setSaveMessage(`Profile saved (version v${updated.profile_version}).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save candidate profile.");
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <div className="space-y-4">
        <SkeletonBlock className="h-44 w-full" />
        <SkeletonBlock className="h-44 w-full" />
      </div>
    );
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-xs text-slate-500">
            No personal information is hardcoded. Changes persist directly to PostgreSQL/SQLite via{" "}
            <code className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-700">
              PUT /api/v1/profile
            </code>
            .
          </p>
          {lastUpdated && (
            <p className="mt-1 text-[11px] text-slate-400">
              Profile version v{profileVersion} · Last saved (IST): {formatToIST(lastUpdated)}
            </p>
          )}
        </div>
        <button
          type="submit"
          disabled={saving}
          className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-slate-800 disabled:opacity-60"
        >
          <Save className="h-3.5 w-3.5" />
          {saving ? "Saving..." : "Save Profile"}
        </button>
      </div>

      {error && <ErrorBanner title="Profile error" message={error} onRetry={() => void loadProfile()} />}
      {saveMessage && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-800">
          <CheckCircle2 className="h-4 w-4 text-emerald-600" />
          {saveMessage}
        </div>
      )}

      {/* Personal & Eligibility Basics */}
      <Card>
        <CardHeader
          title="Personal &amp; Eligibility Information"
          description="Used for future age-limit, nationality, and domicile rule evaluation"
        />
        <div className="grid grid-cols-1 gap-4 p-5 sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <label className={LABEL_CLASS}>Full Name</label>
            <input
              className={INPUT_CLASS}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Enter full name"
            />
          </div>
          <div>
            <label className={LABEL_CLASS}>Email</label>
            <input
              type="email"
              className={INPUT_CLASS}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="name@example.com"
            />
          </div>
          <div>
            <label className={LABEL_CLASS}>Phone</label>
            <input
              className={INPUT_CLASS}
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="+91 ..."
            />
          </div>
          <div>
            <label className={LABEL_CLASS}>Date of Birth</label>
            <input
              type="date"
              className={INPUT_CLASS}
              value={dob}
              onChange={(e) => setDob(e.target.value)}
            />
          </div>
          <div>
            <label className={LABEL_CLASS}>Nationality</label>
            <input
              className={INPUT_CLASS}
              value={nationality}
              onChange={(e) => setNationality(e.target.value)}
              placeholder="e.g. Indian"
            />
          </div>
          <div>
            <label className={LABEL_CLASS}>Home State</label>
            <input
              className={INPUT_CLASS}
              value={homeState}
              onChange={(e) => setHomeState(e.target.value)}
              placeholder="e.g. Tamil Nadu"
            />
          </div>
          <div>
            <label className={LABEL_CLASS}>State of Domicile (optional)</label>
            <input
              className={INPUT_CLASS}
              value={stateOfDomicile}
              onChange={(e) => setStateOfDomicile(e.target.value)}
              placeholder="Never assumed if blank"
            />
          </div>
          <div>
            <label className={LABEL_CLASS}>Category (optional)</label>
            <select
              className={INPUT_CLASS}
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              <option value="">Not specified (UNKNOWN)</option>
              <option value="GENERAL">General / UR</option>
              <option value="OBC">OBC</option>
              <option value="SC">SC</option>
              <option value="ST">ST</option>
              <option value="EWS">EWS</option>
              <option value="PWD">PwD</option>
            </select>
          </div>
          <div>
            <label className={LABEL_CLASS}>Gender (optional, rule-only)</label>
            <select
              className={INPUT_CLASS}
              value={gender}
              onChange={(e) => setGender(e.target.value)}
            >
              <option value="">Not specified</option>
              <option value="FEMALE">Female</option>
              <option value="MALE">Male</option>
              <option value="OTHER">Other</option>
            </select>
          </div>
        </div>
      </Card>

      {/* Education */}
      <Card>
        <CardHeader
          title="Education &amp; Graduation Timeline"
          description="Actual graduation date is kept separate from expected graduation date"
        />
        <div className="grid grid-cols-1 gap-4 p-5 sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <label className={LABEL_CLASS}>Degree Level</label>
            <select
              className={INPUT_CLASS}
              value={degreeLevel}
              onChange={(e) => setDegreeLevel(e.target.value)}
            >
              <option value="">Select level...</option>
              <option value="HIGH_SCHOOL">High School / 12th</option>
              <option value="DIPLOMA">Diploma</option>
              <option value="UNDERGRADUATE">Undergraduate</option>
              <option value="POSTGRADUATE">Postgraduate</option>
              <option value="DOCTORATE">Doctorate</option>
            </select>
          </div>
          <div>
            <label className={LABEL_CLASS}>Degree</label>
            <input
              className={INPUT_CLASS}
              value={degree}
              onChange={(e) => setDegree(e.target.value)}
              placeholder="e.g. B.E. / B.Tech"
            />
          </div>
          <div>
            <label className={LABEL_CLASS}>Specialization</label>
            <input
              className={INPUT_CLASS}
              value={specialization}
              onChange={(e) => setSpecialization(e.target.value)}
              placeholder="e.g. Computer Science"
            />
          </div>
          <div>
            <label className={LABEL_CLASS}>University</label>
            <input
              className={INPUT_CLASS}
              value={university}
              onChange={(e) => setUniversity(e.target.value)}
              placeholder="Institution / University"
            />
          </div>
          <div>
            <label className={LABEL_CLASS}>Current Education Status</label>
            <select
              className={INPUT_CLASS}
              value={educationStatus}
              onChange={(e) => setEducationStatus(e.target.value as EducationStatus | "")}
            >
              <option value="">Select status...</option>
              <option value="PURSUING">Pursuing</option>
              <option value="FINAL_YEAR">Final Year</option>
              <option value="GRADUATED">Graduated</option>
              <option value="POST_GRADUATE">Post Graduate</option>
              <option value="UNKNOWN">Unknown</option>
            </select>
          </div>
          <div>
            <label className={LABEL_CLASS}>Actual Graduation Date (if completed)</label>
            <input
              type="date"
              className={INPUT_CLASS}
              value={graduationDate}
              onChange={(e) => setGraduationDate(e.target.value)}
            />
          </div>
          <div>
            <label className={LABEL_CLASS}>Expected Graduation Date</label>
            <input
              type="date"
              className={INPUT_CLASS}
              value={expectedGraduation}
              onChange={(e) => setExpectedGraduation(e.target.value)}
            />
          </div>
          <div>
            <label className={LABEL_CLASS}>Result Availability Window</label>
            <input
              className={INPUT_CLASS}
              value={resultWindow}
              onChange={(e) => setResultWindow(e.target.value)}
              placeholder="e.g. June–July 2027"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={LABEL_CLASS}>CGPA</label>
              <input
                type="number"
                step="0.01"
                min="0"
                max="100"
                className={INPUT_CLASS}
                value={cgpa}
                onChange={(e) => setCgpa(e.target.value)}
                placeholder="8.50"
              />
            </div>
            <div>
              <label className={LABEL_CLASS}>Scale</label>
              <input
                type="number"
                step="0.1"
                min="1"
                max="100"
                className={INPUT_CLASS}
                value={cgpaScale}
                onChange={(e) => setCgpaScale(e.target.value)}
              />
            </div>
          </div>
          <div>
            <label className={LABEL_CLASS}>Percentage (optional)</label>
            <input
              type="number"
              step="0.01"
              min="0"
              max="100"
              className={INPUT_CLASS}
              value={percentage}
              onChange={(e) => setPercentage(e.target.value)}
              placeholder="e.g. 82.5"
            />
          </div>
          <div>
            <label className={LABEL_CLASS}>Active Backlogs (optional)</label>
            <input
              type="number"
              min="0"
              max="100"
              className={INPUT_CLASS}
              value={activeBacklogs}
              onChange={(e) => setActiveBacklogs(e.target.value)}
              placeholder="Leave blank if unknown"
            />
          </div>
          <div>
            <label className={LABEL_CLASS}>Work Experience (months)</label>
            <input
              type="number"
              min="0"
              max="720"
              className={INPUT_CLASS}
              value={experienceMonths}
              onChange={(e) => setExperienceMonths(e.target.value)}
              placeholder="0 for fresher"
            />
          </div>
          <div className="sm:col-span-2 lg:col-span-3">
            <label className={LABEL_CLASS}>Relevant Certificates (comma-separated)</label>
            <input
              className={INPUT_CLASS}
              value={certificatesInput}
              onChange={(e) => setCertificatesInput(e.target.value)}
              placeholder="e.g. AWS SAA, GATE CS 2026"
            />
          </div>
        </div>
      </Card>

      {/* Skills */}
      <Card>
        <CardHeader
          title="Technical Skills"
          description="Add skills with proficiency levels for future job matching"
        />
        <div className="space-y-4 p-5">
          <div className="flex flex-wrap gap-2">
            {skills.length === 0 ? (
              <span className="text-xs text-slate-400">No skills added yet.</span>
            ) : (
              skills.map((skill) => (
                <Badge key={skill.name} tone="slate" className="py-1 pl-2.5 pr-1.5">
                  <span className="font-medium text-slate-800">{skill.name}</span>
                  <span className="text-[10px] text-slate-500">· {skill.proficiency}</span>
                  <button
                    type="button"
                    onClick={() => removeSkill(skill.name)}
                    className="ml-1 rounded p-0.5 text-slate-400 hover:bg-slate-200 hover:text-rose-600"
                    aria-label={`Remove ${skill.name}`}
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </Badge>
              ))
            )}
          </div>

          <div className="grid grid-cols-1 gap-3 border-t border-border pt-4 sm:grid-cols-12">
            <div className="sm:col-span-4">
              <input
                className="w-full rounded-lg border border-border bg-surface px-3 py-2 text-xs focus:border-brand focus:outline-none"
                value={newSkillName}
                onChange={(e) => setNewSkillName(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    addSkill();
                  }
                }}
                placeholder="Skill name (e.g. Python, SQL)"
              />
            </div>
            <div className="sm:col-span-3">
              <input
                className="w-full rounded-lg border border-border bg-surface px-3 py-2 text-xs focus:border-brand focus:outline-none"
                value={newSkillCategory}
                onChange={(e) => setNewSkillCategory(e.target.value)}
                placeholder="Category (optional)"
              />
            </div>
            <div className="sm:col-span-3">
              <select
                className="w-full rounded-lg border border-border bg-surface px-3 py-2 text-xs focus:border-brand focus:outline-none"
                value={newSkillLevel}
                onChange={(e) => setNewSkillLevel(e.target.value as SkillProficiency)}
              >
                <option value="BEGINNER">Beginner</option>
                <option value="INTERMEDIATE">Intermediate</option>
                <option value="ADVANCED">Advanced</option>
                <option value="EXPERT">Expert</option>
                <option value="UNKNOWN">Unknown</option>
              </select>
            </div>
            <div className="sm:col-span-2">
              <button
                type="button"
                onClick={addSkill}
                className="inline-flex w-full items-center justify-center gap-1 rounded-lg border border-border bg-surface px-3 py-2 text-xs font-medium text-slate-700 hover:bg-surface-muted"
              >
                <Plus className="h-3.5 w-3.5" />
                Add
              </button>
            </div>
          </div>
        </div>
      </Card>

      {/* Preferences & Monitoring */}
      <Card>
        <CardHeader
          title="Targeting &amp; Monitoring Preferences"
          description="Roles, geographic scope, minimum compensation floor, and alert cadence"
        />
        <div className="space-y-5 p-5">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <div className="sm:col-span-2">
              <label className={LABEL_CLASS}>Preferred Job Roles (comma-separated)</label>
              <input
                className={INPUT_CLASS}
                value={rolesInput}
                onChange={(e) => setRolesInput(e.target.value)}
                placeholder="e.g. Software Engineer, Backend Developer, Data Analyst"
              />
            </div>
            <div>
              <label className={LABEL_CLASS}>Minimum Annual Compensation (INR)</label>
              <input
                type="number"
                min="0"
                step="50000"
                className={INPUT_CLASS}
                value={minCompensation}
                onChange={(e) => setMinCompensation(e.target.value)}
                placeholder="600000"
              />
            </div>
            <div className="sm:col-span-2">
              <label className={LABEL_CLASS}>Preferred Locations (comma-separated)</label>
              <input
                className={INPUT_CLASS}
                value={locationsInput}
                onChange={(e) => setLocationsInput(e.target.value)}
                placeholder="All India, Tamil Nadu"
              />
            </div>
            <div>
              <label className={LABEL_CLASS}>Urgent Alert Window (days before deadline)</label>
              <input
                type="number"
                min="1"
                max="60"
                className={INPUT_CLASS}
                value={urgentDays}
                onChange={(e) => setUrgentDays(e.target.value)}
              />
            </div>
          </div>

          <div>
            <span className={LABEL_CLASS}>Government Recruitment Categories</span>
            <div className="mt-2 flex flex-wrap gap-2">
              {GOV_CATEGORIES.map((cat) => {
                const selected = govCategories.includes(cat);
                return (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => toggleGovCategory(cat)}
                    className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                      selected
                        ? "border-brand bg-brand-soft text-brand-text"
                        : "border-border bg-surface text-slate-600 hover:bg-surface-muted"
                    }`}
                  >
                    {CATEGORY_LABELS[cat]}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex flex-wrap gap-6 border-t border-border pt-4">
            <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={dailyDigest}
                onChange={(e) => setDailyDigest(e.target.checked)}
                className="h-4 w-4 rounded border-slate-300 text-brand focus:ring-brand"
              />
              Enable Daily Digest monitoring
            </label>
            <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={urgentAlerts}
                onChange={(e) => setUrgentAlerts(e.target.checked)}
                className="h-4 w-4 rounded border-slate-300 text-brand focus:ring-brand"
              />
              Enable Urgent Deadline alerts
            </label>
          </div>
        </div>
      </Card>
    </form>
  );
}

