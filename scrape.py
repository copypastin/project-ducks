# This project is based of an older rate my professors scraper, rewritten to use Playwright instead of Selenium.
# The original project can be found at: https://github.com/highlyavailable/RateMyProfessor.com-Web-Scraper
# Thank you Peter Bryant and other contributors for your awesome work!

# Apparent Issues:
# - The script may not handle all edge cases, such as professors with no ratings, reviews, or if they have 3 word names.
# - The Playwright selectors may need to be updated if the website structure changes.
# - Pop-ups can and will interfere with scraping, additional handling may be needed.

# Standard library imports
import csv
import os
import argparse
import re

# Playwright imports
from playwright.sync_api import (
    sync_playwright, 
    Playwright, 
    Browser, 
    Page, 
    Locator,
    TimeoutError as PlaywrightTimeoutError,
    Error as PlaywrightError,
)

# RMP professor search URL
const_rmp_search_url = 'https://www.ratemyprofessors.com/search/professors'
const_print_stats = False

class RMPSchool:
    """
    Represents an instance of a school listed on RateMyProfessors.com, converted to use Playwright.
    """

    def __init__(self, playwright: Playwright, school_id: int):
        """
        Constructor for RMPSchool class.
        :param playwright (Playwright): The Playwright instance.
        :param school_id (int): The unique school ID for RateMyProfessor.
        """
        self.playwright = playwright
        self.school_id = school_id
        self.rmp_professors_endpoint = f"{const_rmp_search_url}/{school_id}?q=*"

        self.browser: Browser | None = None
        self.page: Page | None = None
        
        # Reference to the show more button locator
        self.show_more_button: Locator | None = None
        # Variable to indicate completion
        self.scrape_complete = False

        # Attributes for the School
        self.school_name = ""
        self.num_professors = "0"
        self.professors_list = []

    def run_scrape(self):
        """
        Launches the browser and runs the full scraping process.
        """
        # Browser launch arguments
        browser_args = [
            '--ignore-certificate-errors',
            '--ignore-ssl-errors',
            '--allow-running-insecure-content',
            '--start-maximized',
        ]
        
        print("Launching browser...")
        self.browser = self.playwright.chromium.launch(
            headless=False,  # Set to False to watch it run
            args=browser_args,
            ignore_default_args=['--enable-logging'] # Equiv. of excludeSwitches
        )
                
        # Create context and page
        context = self.browser.new_context()
        self.page = context.new_page()

        try:
            # Load the RMP professors search page
            print(f"Navigating to: {self.rmp_professors_endpoint}")
            self.page.goto(self.rmp_professors_endpoint, timeout=120000) # 120 seconds timeout

            # --- Main Scrape Logic ---
            self.handle_cookie_dialog() # Close cookie modal if it appears
            self.school_name = self.get_school_name()
            print(f"School: {self.school_name}")
            
            self.num_professors = self.get_num_professors()
            print(f"Professors found: {self.num_professors}")
            
            self.get_professors_list() # This is the main scrape loop
            
            # --- File Dumping Logic ---
            school_name_fp = self.school_name.replace(' ', '').replace('-', '_').lower()
            script_directory = os.path.dirname(os.path.abspath(__file__))
            
            # Use os.path.join for cross-platform compatibility
            filename = os.path.join('output_data', f'{school_name_fp}_professors.csv')
            full_path = os.path.join(script_directory, filename)

            # Ensure the output directory exists
            os.makedirs(os.path.dirname(full_path), exist_ok=True)
            
            print(f"Dumping data to {full_path}...")
            self.dump_professors_list_to_csv(full_path)
            
            if const_print_stats:
                print("Running statistics...")
                # rmp_stats(full_path, school_name_fp) # Uncomment when rmp_stats is available
            
            print("Scrape complete.")

        except PlaywrightError as e:
            print(f"A critical Playwright error occurred: {e}")
        except Exception as e:
            print(f"An unexpected error occurred: {e}")
        finally:
            if self.browser:
                print("Closing browser.")
                self.browser.close()

    def handle_cookie_dialog(self):
        """Closes the cookie consent dialog if it appears."""
        try:
            # This locator finds the "Close" button on the cookie dialog
            close_button = self.page.get_by_role("button", name="Close").first
            # Wait for it, but with a short timeout.
            close_button.wait_for(state="visible", timeout=5000) 
            print("Closing cookie dialog...")
            close_button.click()
            # Wait for it to be gone
            close_button.wait_for(state="hidden", timeout=5000)
        except PlaywrightTimeoutError:
            # No dialog found, which is fine.
            print("No cookie dialog found or it auto-closed.")
            pass
        except Exception as e:
            print(f"Error handling cookie dialog: {e}")
            pass # Continue anyway



    def get_school_name(self):
        """Fetches the school name from the professors search endpoint."""

        selector = '//*[@id="root"]/div/div/div[2]/main/div[1]/div[1]/h1/span/b'
        try:
            school_name_element = self.page.locator(selector).first

            school_name = school_name_element.text_content(timeout=10000)
            return school_name.strip()
        except PlaywrightTimeoutError:
            print("Error: Could not find school name.")
            return "Unknown School"

    def get_num_professors(self):
        """Fetches the number of professors from the professors search endpoint."""
        xpath = '//*[@id="root"]/div/div/div[2]/main/div[1]/div[1]/h1'
        try:
            header_element = self.page.locator(xpath).first
            header_text = header_element.text_content(timeout=10000)
            # Original logic: "100 professors" -> "100"
            num_professors = header_text.split('professors')[0].strip()
            # Handle "Showing 1-8 of 100" case
            if "of " in num_professors:
                 num_professors = num_professors.split('of ')[-1]
            return num_professors
        except Exception as e:
            print(f"Error getting professor count: {e}. Defaulting to 0.")
            return "0"

    def gen_next_professor_element(self, idx):
        """
        Fetches the next professor object using the IDX value for the XPath.
        If there is no next element, try pressing the show more button for more.
        """
        try:
            #//*[@id="root"]/div/div/div[2]/main/div[1]/div[2]
            print(f"Fetching professor element at index {idx}...")
            new_professor_xpath = f'//*[@id="root"]/div/div/div[2]/main/div[1]/div[2]/a[{idx}]'
            new_prof_elem = self.page.locator(new_professor_xpath).first
            
            # Check if it exists without waiting long
            new_prof_elem.wait_for(state="visible", timeout=1000) 
            return new_prof_elem
            
        except PlaywrightTimeoutError:
            # This is the (IndexError, NoSuchElementException) block
            # print("New Professor Element not found. Pressing button...")
            
            if not self.push_show_more_button():
                # push_show_more_button returned False (no button)
                self.scrape_complete = True
                return 1
            
            # If button was pushed, try to find the element again
            try:
                new_professor_xpath = f"//*[@id='root']/div/div/div[2]/main/div[1]/div[2]/a[{idx}]"
                new_prof_elem = self.page.locator(new_professor_xpath).first
                new_prof_elem.wait_for(state="visible", timeout=10000) # Longer wait
                return new_prof_elem
            except PlaywrightTimeoutError:
                # print("Element not found even after click.")
                self.scrape_complete = True
                return 1
        except Exception as e:
            print(f"Gen_Next_Professor_Element: Some other error occured - \n {e}")
            self.scrape_complete = True
            return 1

    def set_show_more_button(self):
        """Find the Show More button, and stores the Locator"""
        try:
            # Original Xpath: '//*[@id="root"]/div/div/div[4]/div[1]/div[1]/div[4]/button'
            # A role-based locator is more robust
            new_button_xpath = '//*[@id="root"]/div/div/div[2]/main/div[1]/div[3]/button'
            self.show_more_button = self.page.locator(new_button_xpath)
            # Wait for it to be visible
            self.show_more_button.wait_for(state="visible", timeout=10000)
        except PlaywrightTimeoutError:
            # print("Set Show More Button: No button found (likely end of list or single page).")
            self.show_more_button = None
        except Exception as e:
            # print(f"Set Show More Button: Some error occurred \n {e}")
            self.show_more_button = None # Assume no button

    def push_show_more_button(self, mod_eight=False):
        """Push the show_more_button"""
        if self.show_more_button is None:
            # print("No 'Show More' button to push.")
            return False # No button

        try:
            print("Searching for more Professors...")
            self.show_more_button.click()
            
            # Replicating the original's 3-second sleep.
            # A better wait would be for a specific new element to appear,
            # but gen_next_professor_element() handles that.
            self.page.wait_for_timeout(3000)
            
            # Re-find the button (as in original's StaleElement block)
            self.set_show_more_button()
            return True
            
        except (PlaywrightError, PlaywrightTimeoutError) as e:
            # Error clicking. Assume button is gone.
            # print(f"Push Show More Button: Error: {e}")
            self.show_more_button = None
            return False

    def get_professors_list(self):
        """Fetches the list of professors from the professors search endpoint."""

        print("Search Started!")
        self.set_show_more_button() # Initial find

        professor_idx = 0
        while not self.scrape_complete:
            try:
                professor_idx += 1
                new_professor_text = ""
                new_prof_elem = self.gen_next_professor_element(professor_idx)

                if new_prof_elem == 1: # Signal for completion
                    print("gen_next_professor_element signaled completion.") 

                new_professor_text = new_prof_elem.text_content()
                
                # professor_attr_list = new_professor_text.split('\n')
                print(f"Professor {professor_idx} attributes: {new_professor_text}") # Debug print

                new_prof_obj = RMPProfessor(new_professor_text)
                # store the object (dump routine will call to_dict())
                self.professors_list.append(new_prof_obj)
                print(new_prof_obj) # Print the new professor object

                # This logic is from the original script.
                # It clicks "Show More" every 8 professors.
                if professor_idx % 8 == 0:
                    self.push_show_more_button(mod_eight=True)
                    # Replicating original sleep
                    self.page.wait_for_timeout(3000) 
                    continue

                if str(professor_idx) == self.num_professors:
                    print("IDX Reached num professors")
                    self.scrape_complete = True

            except PlaywrightError as e:
                # This block is for if .text_content() or RMPProfessor() fails
                if new_professor_text == "":
                    # Equiv. of NoSuchElementException block
                    print(f"Error processing professor {professor_idx}. Retrying...")
                    professor_idx -= 1
                    continue
                else:
                    print(f"Error processing text for professor {professor_idx}. Exiting...")
                    print(f"Text was: {new_professor_text}")
                    break
            except Exception as e:
                # a different error occurred
                print(f"Error Occured while getting professor list: {e}. Going to the next professor.")
        
        print(f"Scrape loop finished. Total professors scraped: {len(self.professors_list)}")


    def dump_professors_list_to_csv(self, file_path):
        """Dumps the professors list to a CSV file. Accepts RMPProfessor instances or dicts."""
        fieldnames = [
            'name',
            'department',
            'rating',
            'num_ratings',
            'would_take_again_pct',
            'level_of_difficulty'
        ]

        # Ensure directory exists
        os.makedirs(os.path.dirname(file_path), exist_ok=True)

        with open(file_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()

            for professor in self.professors_list:
                if hasattr(professor, 'to_dict'):
                    row = professor.to_dict()
                elif isinstance(professor, dict):
                    row = professor
                else:
                    row = {
                        'name': getattr(professor, 'name', 'N/A'),
                        'department': getattr(professor, 'department', 'N/A'),
                        'rating': getattr(professor, 'rating', 'N/A'),
                        'num_ratings': getattr(professor, 'num_ratings', 0),
                        'would_take_again_pct': getattr(professor, 'would_take_again_pct', 'N/A'),
                        'level_of_difficulty': getattr(professor, 'level_of_difficulty', 'N/A'),
                    }
                # Ensure numeric fields are serialized cleanly
                try:
                    row['rating'] = float(row['rating']) if row['rating'] != 'N/A' else 'N/A'
                except Exception:
                    pass
                try:
                    row['num_ratings'] = int(re.sub(r'[^\d]', '', str(row.get('num_ratings', 0))))
                except Exception:
                    pass
                try:
                    row['would_take_again_pct'] = int(re.sub(r'[^\d]', '', str(row.get('would_take_again_pct', 'N/A'))))
                except Exception:
                    pass
                try:
                    row['level_of_difficulty'] = float(row['level_of_difficulty']) if row['level_of_difficulty'] != 'N/A' else 'N/A'
                except Exception:
                    pass

                writer.writerow({k: row.get(k, '') for k in fieldnames})

class RMPProfessor:
    """
    Parses the text block from a professor card.
    """
    def __init__(self, professor_attr_list):
        self.name = None
        self.department = None
        self.rating = None
        self.num_ratings = None
        self.would_take_again_pct = None
        self.level_of_difficulty = None
        
        # Initialize all to "N/A" or 0 as a sane default
        # This prevents 'None' from appearing if parsing fails
        self.name = "N/A"
        self.department = "N/A"
        self.rating = "N/A"
        self.num_ratings = 0
        self.would_take_again_pct = "N/A"
        self.level_of_difficulty = "N/A"
        
        self.get_attr_from_list(professor_attr_list)

    def get_attr_from_list(self, professor_attr_list):
        # Editor's note: This was really painful to do, a lot of AI help was used.
        # Data was could be really messy and inconsistent, dont know if this could be improved further.
        # Sample data: "QUALITY5.01 ratingsHelen LambBiologyDiablo Valley College100% would take again 2 level of difficulty"
        # Yes the spacing is formatting of the data is horrendous
        
        try:
            # --- NORMALIZATION (Fixing input data issues) ---

            # If a raw string is passed (not a list/tuple), turn it into a list of lines
            if isinstance(professor_attr_list, str):
                if '\n' in professor_attr_list:
                    professor_attr_list = [line.strip() for line in professor_attr_list.splitlines() if line.strip()]
                else:
                    professor_attr_list = [professor_attr_list.strip()]

            # NEW: Detect if we were given a list of characters (e.g., ['Q', 'U', 'A',...])
            # If so, join it back into a single string and wrap it in a list.
            if isinstance(professor_attr_list, (list, tuple)) and len(professor_attr_list) > 1 and len(professor_attr_list[0]) == 1:
                print("Warning: Detected char list input. Joining to string.")
                professor_attr_list = ["".join(professor_attr_list)]

            # Normalize when Playwright returns a one-element list with newlines
            if isinstance(professor_attr_list, (list, tuple)) and len(professor_attr_list) == 1 and isinstance(professor_attr_list[0], str) and '\n' in professor_attr_list[0]:
                professor_attr_list = [line.strip() for line in professor_attr_list[0].splitlines() if line.strip()]

            # --- PARSING LOGIC ---

            # Case 1: Text already tokenized into expected list indices
            # (Original logic for clean list-based input)
            if len(professor_attr_list) > 1:
                try:
                    self.rating = float(professor_attr_list[1])
                except Exception:
                    self.rating = professor_attr_list[1]
                try:
                    self.num_ratings = int(re.sub(r'[^\d]', '', professor_attr_list[2]))
                except Exception:
                    m = re.search(r'([0-9,]+)', str(professor_attr_list[2]))
                    self.num_ratings = int(m.group(1).replace(',', '')) if m else 0

                self.name = professor_attr_list[3] if len(professor_attr_list) > 3 else "N/A"
                self.department = professor_attr_list[4] if len(professor_attr_list) > 4 else "N/A"

                if len(professor_attr_list) > 6:
                    try:
                        self.would_take_again_pct = int(re.sub(r'[^\d]', '', professor_attr_list[6]))
                    except Exception:
                        self.would_take_again_pct = professor_attr_list[6]
                if len(professor_attr_list) > 8:
                    try:
                        self.level_of_difficulty = float(professor_attr_list[8])
                    except Exception:
                        self.level_of_difficulty = professor_attr_list[8]
                return

            # Case 2: Single long concatenated string (Fallback)
            s = professor_attr_list[0] if (professor_attr_list and isinstance(professor_attr_list[0], str)) else ""
            if not s:
                print("Error: Empty or invalid professor attribute list.")
                return

            # --- STRING CLEANUP (The most important part) ---

            # NEW: Fix smashed rating/num_ratings (e.g., "QUALITY4.263ratings")
            # This splits "4.263" into "4.2" and "63" based on the pattern X.Y(rest)
            # Example: "QUALITY4.263 ratings" -> "QUALITY4.2 63 ratings"
            # Example: "QUALITY2.987 ratings" -> "QUALITY2.9 87 ratings"
            s = re.sub(
                r'(QUALITY\s*)([0-9]+\.[0-9])([0-9,]+)(\s*ratings)', 
                r'\1\2 \3\4', 
                s, 
                flags=re.IGNORECASE
            )

            # Insert spaces where CamelCase or digit-letter boundaries were merged
            s = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', r' ', s)  # e.g., "ratingsDominic" -> "ratings Dominic"
            s = re.sub(r'(?<=[A-Za-z])(?=[0-9])', r' ', s)  # e.g., "QUALITY4.2" -> "QUALITY 4.2"
            s = re.sub(r'(?<=[0-9])(?=[A-Za-z])', r' ', s)  # e.g., "87ratings" -> "87 ratings"
            s = re.sub(r'\s+', ' ', s).strip() # Consolidate all whitespace

            # NEW: Define a single, more robust master pattern
            # It now handles integers OR floats for rating and difficulty
            master_pattern = re.compile(
                r"QUALITY\s*([0-9]+(?:\.[0-9]+)?)"             # G1: Rating (e.g., 2.9 or 3)
                r"\s*([0-9,]+)\s*ratings"                      # G2: Num Ratings (e.g., 63)
                r"(.*?)"                                      # G3: Name/Dept/School block
                r"([0-9]{1,3})\s*%?.*?would take again"        # G4: Take Again % (e.g., 81)
                r"\s*([0-9]+(?:\.[0-9]+)?)\s*level of difficulty",  # G5: Difficulty (e.g., 3.5 or 3)
                re.IGNORECASE | re.DOTALL
            )
            
            m = master_pattern.search(s)
            
            if m:
                # We have a match! Populate all fields from the regex groups.
                try:
                    self.rating = float(m.group(1))
                except Exception:
                    self.rating = m.group(1)
                
                try:
                    self.num_ratings = int(m.group(2).replace(',', ''))
                except Exception:
                    self.num_ratings = m.group(2)
                
                try:
                    self.would_take_again_pct = int(m.group(4))
                except Exception:
                    self.would_take_again_pct = m.group(4)

                try:
                    self.level_of_difficulty = float(m.group(5))
                except Exception:
                    self.level_of_difficulty = m.group(5)

                # Parse the Name/Dept/School block from Group 3
                name_dept_school_block = m.group(3).strip()
                
                # Heuristic split for name and department
                # Use a specific school name if known, otherwise general terms
                school_kw = re.search(r'\b(Diablo Valley College|College|University|School|Institute)\b', name_dept_school_block, re.IGNORECASE)
                
                pre_school_text = name_dept_school_block
                if school_kw:
                    pre_school_text = name_dept_school_block[:school_kw.start()].strip()
                
                tokens = pre_school_text.split()
                
                if len(tokens) >= 3:
                    # Assumes Name (first two tokens), rest is Department
                    self.name = ' '.join(tokens[:2])
                    self.department = ' '.join(tokens[2:])
                elif len(tokens) == 2:
                    self.name = ' '.join(tokens)
                    self.department = "N/A" # No department, just name
                elif len(tokens) == 1:
                    self.name = tokens[0]
                    self.department = "N/A"
                else:
                    self.name = "N/A" # Block was empty
                    self.department = "N/A"
                
                return # Successfully parsed

            else:
                # NEW: Add a print statement if the master regex fails
                print(f"Error: Master regex failed to match cleaned string: '{s}'")


        except Exception as e:
            # Final catch-all to prevent crashes
            print(f"Error parsing professor attributes (final fallback): {e}")
            # Attributes will retain their default "N/A" or 0 values
            pass

    def to_dict(self):
        # Returns all the data as a clean dictionary
        return {
            "name": self.name,
            "department": self.department,
            "rating": self.rating,
            "num_ratings": self.num_ratings,
            "would_take_again_pct": self.would_take_again_pct,
            "level_of_difficulty": self.level_of_difficulty
        }

if __name__ == "__main__":

    # Command line argument parser
    parser = argparse.ArgumentParser()

    # Add an argument '-s' or '--sid' to specify the RMP school id
    parser.add_argument(
        "-s", "--sid", help="Specify the RMP school id", type=int)

    # Add an argument '-f' or '--file_path' to specify the file path to store the scraped data
    parser.add_argument(
        "-f", "--file_path", help="Specify the file path to store the scraped data", type=str)

    parser.add_argument(
        "-t", "--statistics", help="Run and Print the statistics of the School", action='store_true')

    parser.add_argument(
        "-config", "--config",
        help="Specify the config file path if you want to use a config file instead of specifying the arguments",
        type=str)

    args = parser.parse_args()
    if args.statistics:
        const_print_stats = True
    
    sid = args.sid

    if not sid:
        print("Error: School ID ('-s' or '--sid') is required.")
        parser.print_help()
    else:
        # This is the main Playwright entry point
        with sync_playwright() as playwright:
            rmp_school = RMPSchool(playwright, sid)
            rmp_school.run_scrape()