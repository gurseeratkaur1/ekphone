// Only replace generated roster labels. Names never determine access or ownership.
const pupils = "Aarav Diya Ishaan Tara Arjun Riya Anaya Mira Kiara Vivaan Kabir Ira Dev Sara Ayaan Zoya Nisha Maya Kunal Jiya Yash Veda Samar Neil Pari Ravi Anika Veer Neha Aarush Asha Advik Sia Dhruv Aanya Vihaan Anvi Rhea Aditya Arya Mehul Siya Arnav Isha Adya Varun Avni Zain Navya Ansh Esha Reyansh Myra".split(" ");
const parents = "Priya Amit Naina Vikram Anita Sanjay Kavita Anil Shreya Kiran Nitin Aditi Deepa Rohan Manu Pooja Sameer Neelam Rohit Lata Imran Ritu".split(" ");
const surnames = "Sharma Singh Patel Das Kapoor Menon Verma Nair Ali Yadav Rao Joshi Jain Sen Shah Iyer Khan Gupta Kumar Bose Roy".split(" ");

const teachers: Record<string, string> = {
  T11: "Meera Rao", T12: "Rohan Das", T13: "Sana Ali", T14: "Neha Shah", T15: "Vikram Sen",
  T21: "Kavita Singh", T22: "Amit Roy", T23: "Nisha Verma", T24: "Ravi Joshi", T25: "Pooja Jain",
  T31: "Arjun Patel", T32: "Priya Nair", T33: "Isha Gupta", T34: "Anil Kumar", T35: "Diya Ghosh",
  T41: "Riya Menon", T42: "Omar Khan", T43: "Simran Kaur", T44: "Dev Iyer", T45: "Tara Bose",
};

export function childName({ childId, displayName }: { childId: string; displayName: string }) {
  if (displayName && displayName !== `Student ${childId}` && displayName !== childId) return displayName;
  const index = Number(/^C(\d+)$/i.exec(childId)?.[1]) - 1;
  return pupils[index % pupils.length] || displayName || childId;
}

export function teacherName(names: Record<string, string> | undefined, id: string) {
  const name = names?.[id];
  return name && name !== `Teacher ${id}` ? name : teachers[id] || name || id;
}

export function accountLabel(username: string) {
  if (username === "coordinator") return "Anjali Desai";
  const teacher = /^teacher-(T\d+)$/i.exec(username)?.[1].toUpperCase();
  if (teacher && teachers[teacher]) return teachers[teacher];
  const index = Number(/^parent-h(\d+)$/i.exec(username)?.[1]) - 1;
  // The two lists have coprime lengths, giving 462 distinct parent names.
  if (index >= 0) return `${parents[index % parents.length]} ${surnames[index % surnames.length]}`;
  return username || "Account";
}
